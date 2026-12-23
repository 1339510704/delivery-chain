# -*- coding: utf-8 -*-
"""锁住两条业务规则的区分能力，防止退回「全命中 / 永不命中」。

2026-12-24 修的两个判定 bug：

1. 替代料规则：原来是「material 里含 + 就算替代料」，而演示数据 7 张单
   的 material 全是 120+120+120 这种写法、全部含 +，结果对每张单都命中、
   每张都扣 8%，等于一个对所有订单恒定的折扣，没有区分能力。
   改成按瓦楞层数判（五层及以上才有替代克重方案）。

2. 新客户规则：原来是「客户名里含『新客户』三个字」，演示数据客户叫
   新叶饮料、禾丰生鲜，永远不含，数量又都不到 10 万只，所以商务审批
   节点整条动线不出现。改成读 orders.csv 的 customer_type 列。
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import model, planner, promise  # noqa: E402
from engine.fine import schedule_bottlenecks  # noqa: E402

DATA = ROOT / 'data'
WEEK_START = model.WEEK_START
RULE = ['替代料需确认替代方案（把握度 -8%）']


class RuleDiscriminationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.orders = model.load_orders(str(DATA / 'orders.csv'))
        resources = model.load_resources(str(DATA / 'resources.csv'))
        routing = model.load_routing(str(DATA / 'routing.csv'))
        cls.ops = model.build_ops(cls.orders, routing)
        cls.entries, _ = schedule_bottlenecks(cls.orders, cls.ops, resources, WEEK_START)

    # ---- 替代料 ----
    def test_三层瓦楞不算替代料场景(self):
        three = [o for o in self.orders if len(o.material.split('+')) == 3]
        self.assertTrue(three, '演示数据里应该有三层瓦楞订单')
        for o in three:
            self.assertFalse(o.is_substitute_material, f'{o.id} 三层瓦楞不该判成替代料')

    def test_五层瓦楞才算替代料场景(self):
        five = [o for o in self.orders if len(o.material.split('+')) >= 5]
        self.assertTrue(five, '演示数据里应该有五层瓦楞订单')
        for o in five:
            self.assertTrue(o.is_substitute_material, f'{o.id} 五层瓦楞应该判成替代料')

    def test_替代料规则不是全命中(self):
        """关键回归：修之前是 7/7 全命中，现在必须小于总数。"""
        hit = [
            o.id for o in self.orders
            if any('RSI规则生效' in str(x) for x in
                   promise.build_promise(o, self.entries, self.ops, WEEK_START,
                                         active_rules=RULE).risks)
        ]
        self.assertLess(len(hit), len(self.orders),
                        f'替代料规则又变成全命中了：{hit}')
        self.assertGreater(len(hit), 0, '替代料规则一张都不命中，等于规则失效')

    def test_替代料命中范围与五层瓦楞一致(self):
        five = {o.id for o in self.orders if o.is_substitute_material}
        hit = {
            o.id for o in self.orders
            if any('RSI规则生效' in str(x) for x in
                   promise.build_promise(o, self.entries, self.ops, WEEK_START,
                                         active_rules=RULE).risks)
        }
        self.assertEqual(hit, five, '规则命中范围应该正好等于五层瓦楞订单')

    def test_规则扣分幅度是八个百分点(self):
        target = next(o for o in self.orders if o.is_substitute_material)
        base = promise.build_promise(target, self.entries, self.ops, WEEK_START)
        with_rule = promise.build_promise(target, self.entries, self.ops, WEEK_START,
                                          active_rules=RULE)
        self.assertAlmostEqual(base.confidence - with_rule.confidence, 0.08, places=2)

    # ---- 新客户 ----
    def test_新客户读数据字段(self):
        new_ones = [o for o in self.orders if o.customer_type == 'new']
        self.assertTrue(new_ones, '演示数据里应该有新客户，否则商务审批节点不出现')
        for o in new_ones:
            self.assertTrue(o.is_new_customer, f'{o.id} 标了 new 却没被判成新客户')

    def test_客户名不含新客户三字也能触发(self):
        """演示数据客户名都是真实公司名，不该靠名字里写「新客户」来触发。"""
        for o in self.orders:
            self.assertNotIn('新客户', o.customer)
        new_ones = [o for o in self.orders if o.is_new_customer]
        self.assertTrue(new_ones, '新客户规则没命中任何订单')

    def test_新客户会走商务审批(self):
        for o in self.orders:
            steps = [s['agent'] for s in planner.plan_for_order(o)['steps']]
            if o.is_new_customer:
                self.assertIn('商务审批', steps, f'{o.id} 是新客户却没走商务审批')
            elif o.qty < 100000:
                self.assertNotIn('商务审批', steps,
                                 f'{o.id} 是老客户且数量不到 10 万，不该走商务审批')

    def test_没有订单靠大单兜底(self):
        """演示数据全部不到 10 万只，商务审批只能由新客户触发。"""
        for o in self.orders:
            self.assertLess(o.qty, 100000, f'{o.id} 超过 10 万只，会掩盖新客户规则')

    # ---- 兼容性 ----
    def test_老数据没有customer_type列也能读(self):
        o = model.Order(id='X', customer='某客户', product='箱', print_type='water',
                        project_no='10', qty=1000, ups=1, unfold_mm=1000, flute='B',
                        material='120+120+120', colors=1, due=model.date(2026, 11, 20),
                        priority=3, status='confirmed')
        self.assertEqual(o.customer_type, 'regular')
        self.assertFalse(o.is_new_customer)


if __name__ == '__main__':
    unittest.main()
