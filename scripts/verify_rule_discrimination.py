# -*- coding: utf-8 -*-
"""验证两条业务规则现在有区分能力，且旗舰数字没被改动。

背景：演示数据里 7 张单的 material 全是 120+120+120 这种写法（全部含 +），
替代料规则对每张单都命中、每张都扣 8%，等于恒定折扣；客户名里又永远
不含「新客户」三个字，数量也都不到 10 万只，商务审批节点整条动线不出现。

修法：替代料按瓦楞层数（五层及以上才有替代克重方案）判定；新客户读
orders.csv 里新增的 customer_type 列。两个改动都不碰 qty / material /
due_date，所以三档交期这些已对外公布的旗舰数字必须保持不变。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import model, planner, promise  # noqa: E402
from engine.fine import schedule_bottlenecks  # noqa: E402

DATA = ROOT / 'data'
WEEK_START = model.WEEK_START

orders = model.load_orders(str(DATA / 'orders.csv'))
resources = model.load_resources(str(DATA / 'resources.csv'))
routing = model.load_routing(str(DATA / 'routing.csv'))
ops = model.build_ops(orders, routing)
entries, _usage = schedule_bottlenecks(orders, ops, resources, WEEK_START)

RULE = ['替代料需确认替代方案（把握度 -8%）']

print('=== 1 两条规则的命中范围 ===')
print(f'{"订单":<13}{"客户":<9}{"瓦楞":<5}{"新客户":<7}{"替代料":<7}{"商务审批":<8}{"物料展开"}')
for o in orders:
    plan = planner.plan_for_order(o)
    steps = [s['agent'] for s in plan['steps']]
    seg = len(o.material.split('+'))
    print(f'{o.id:<13}{o.customer:<9}{seg}层    '
          f'{"是" if o.is_new_customer else "否":<7}'
          f'{"是" if o.is_substitute_material else "否":<7}'
          f'{"走" if "商务审批" in steps else "跳过":<8}'
          f'{"走" if "物料" in steps else "跳过"}')

print()
print('=== 2 替代料规则命中范围（RSI 生效后）===')
hit = 0
for o in orders:
    base = promise.build_promise(o, entries, ops, WEEK_START)
    with_rule = promise.build_promise(o, entries, ops, WEEK_START, active_rules=RULE)
    fired = any('RSI规则生效' in str(x) for x in with_rule.risks)
    if fired:
        hit += 1
    print(f'  {o.id}  {o.customer:<6} 无规则 {base.confidence:.2f}  '
          f'带规则 {with_rule.confidence:.2f}  {"← 命中扣分" if fired else ""}')
print(f'  命中 {hit}/{len(orders)} 张（修之前是 {len(orders)}/{len(orders)} 全命中）')

print()
print('=== 3 旗舰数字（三档交期 + 把握度）===')
for o in orders:
    c = promise.build_promise(o, entries, ops, WEEK_START)
    print(f'  {o.id}  {o.customer:<6}  最早 {c.earliest}  最可能 {c.likely}  '
          f'最晚 {c.latest}  把握度 {c.confidence:.2f}')
