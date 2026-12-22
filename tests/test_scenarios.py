# -*- coding: utf-8 -*-
"""插单三方案单测：代价必须真算，Pareto 支配必须判对。

重点验三件事：
1. 三个方案都有真实数字，不是写死的文字
2. Pareto 支配判定正确（两个目标都不差且至少一个好才算支配）
3. 排不进的插单必须按最坏情况算，不能当零代价
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.model import load_orders, load_resources, load_routing, WEEK_START
from engine.scenarios import evaluate, CostModel, Scenario, _mark_dominated

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")


def _fixture():
    return (load_orders(os.path.join(DATA, "orders.csv")),
            load_resources(os.path.join(DATA, "resources.csv")),
            load_routing(os.path.join(DATA, "routing.csv")))


REQ_LOOSE = {"id": "20261100201", "qty": 10000, "due": "2026-11-20",
             "print_type": "water", "flute": "B", "material": "120+120+120",
             "ups": 2, "unfold_mm": 800, "material_eta": "2026-11-18", "priority": 9}

REQ_TIGHT = {"id": "20261100202", "qty": 30000, "due": "2026-11-17",
             "print_type": "water", "flute": "C", "material": "150+150+150",
             "ups": 1, "unfold_mm": 1200, "material_eta": "2026-11-15", "priority": 9}

REQ_HUGE = {"id": "20261100203", "qty": 120000, "due": "2026-11-19",
            "print_type": "water", "flute": "B", "material": "120+120+120",
            "ups": 1, "unfold_mm": 1000, "material_eta": "2026-11-16", "priority": 9}

# 100 万只，瓦线工时远超整周产能（约 1700 分钟），跨天拆也排不进——
# 这才是真正的「接不住」，用来守住 unschedulable 分支不能按 0 算。
# 原来的 12 万只在允许跨天之后是排得进的，不能拿它当反例。
REQ_IMPOSSIBLE = {"id": "20261100204", "qty": 1000000, "due": "2026-11-19",
                  "print_type": "water", "flute": "B", "material": "120+120+120",
                  "ups": 1, "unfold_mm": 1000, "material_eta": "2026-11-16", "priority": 9}


class TestParetoDominance(unittest.TestCase):
    """Pareto 支配：两个目标都不差，且至少一个好。"""

    def test_clear_dominance(self):
        a = Scenario("A", "好", slip_days=0.0, cost=100.0)
        b = Scenario("B", "差", slip_days=2.0, cost=500.0)
        _mark_dominated([a, b])
        self.assertFalse(a.dominated)
        self.assertTrue(b.dominated)

    def test_tradeoff_is_not_dominated(self):
        # 一个推迟少但贵，一个推迟多但便宜 —— 都不能算被支配
        a = Scenario("A", "便宜但慢", slip_days=3.0, cost=100.0)
        b = Scenario("B", "快但贵", slip_days=0.0, cost=900.0)
        _mark_dominated([a, b])
        self.assertFalse(a.dominated)
        self.assertFalse(b.dominated)

    def test_tie_is_not_dominated(self):
        a = Scenario("A", "同", slip_days=0.0, cost=0.0)
        b = Scenario("B", "同", slip_days=0.0, cost=0.0)
        _mark_dominated([a, b])
        self.assertFalse(a.dominated)
        self.assertFalse(b.dominated)


class TestInsertScenarios(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.orders, cls.res, cls.rout = _fixture()

    def _eval(self, req, costs=None):
        return evaluate(self.orders, self.res, self.rout, WEEK_START, req, costs)

    def test_three_scenarios_returned(self):
        r = self._eval(REQ_LOOSE)
        self.assertEqual([s["code"] for s in r["scenarios"]], ["A", "B", "C"])
        self.assertEqual(r["method"], "reschedule_x3 + pareto_dominance")

    def test_costs_are_computed_not_hardcoded(self):
        r = self._eval(REQ_LOOSE)
        # 拒单代价 = 数量 × 单只毛利，改毛利必须跟着变
        c = next(s for s in r["scenarios"] if s["code"] == "C")
        self.assertAlmostEqual(c["cost"], 10000 * 0.35, places=1)
        r2 = self._eval(REQ_LOOSE, CostModel(margin_per_unit=1.0))
        c2 = next(s for s in r2["scenarios"] if s["code"] == "C")
        self.assertAlmostEqual(c2["cost"], 10000.0, places=1)

    def test_loose_insert_needs_no_overtime(self):
        # 当周有空余产能时插单直接排进去，不该收加班费
        r = self._eval(REQ_LOOSE)
        a = next(s for s in r["scenarios"] if s["code"] == "A")
        self.assertEqual(a["details"]["overtime_min"], 0.0)
        self.assertEqual(a["cost"], 0.0)

    def test_tight_insert_creates_tradeoff(self):
        # 紧单必须逼出真实取舍：A 让位 / C 丢单，两者不该互相支配
        r = self._eval(REQ_TIGHT)
        self.assertIn("A", r["pareto_front"])
        a = next(s for s in r["scenarios"] if s["code"] == "A")
        c = next(s for s in r["scenarios"] if s["code"] == "C")
        self.assertGreater(a["slip_days"], 0.0)
        self.assertGreater(c["cost"], 0.0)

    def test_unschedulable_insert_is_not_free(self):
        # 100 万只连整周产能都不够，方案 B 必然排不进，必须按最坏情况算，不能是 0
        r = self._eval(REQ_IMPOSSIBLE)
        b = next(s for s in r["scenarios"] if s["code"] == "B")
        self.assertTrue(b["details"].get("unschedulable"))
        self.assertGreater(b["cost"], 0.0)
        self.assertGreater(b["slip_days"], 0.0)

    def test_big_insert_is_actually_scheduled(self):
        # 8 万只的瓦线工时超过单日剩余产能。允许跨天之后它必须真排进去，
        # 不能被判成「排不进」——老版本就是这里让方案 A 的插单凭空消失的。
        req = {"id": "20261100205", "qty": 80000, "due": "2026-11-18",
               "print_type": "water", "flute": "B", "material": "120+120+120",
               "ups": 2, "unfold_mm": 800, "material_eta": "2026-11-16", "priority": 9}
        r = self._eval(req)
        for code in ("A", "B"):
            s = next(x for x in r["scenarios"] if x["code"] == code)
            self.assertIsNotNone(s["details"].get("insert_finish"),
                                 "方案 %s 没把 8 万只的插单排进去" % code)

    def test_plan_a_really_prioritises_insert(self):
        # 方案 A 的「插单优先」要真生效：排序看交期，插单交期最晚，
        # 不把它拉到最前就会排到垫底，A 和 B 算出一样的结果。
        r = self._eval(REQ_TIGHT)
        a = next(s for s in r["scenarios"] if s["code"] == "A")
        b = next(s for s in r["scenarios"] if s["code"] == "B")
        self.assertGreater(len(a["details"]["affected"]), 0,
                           "方案 A 号称插单优先，却没挤掉任何在制订单")
        self.assertEqual(len(b["details"]["affected"]), 0,
                         "方案 B 插单排最后，不该动到在制订单")

    def test_pareto_front_is_subset(self):
        r = self._eval(REQ_HUGE)
        self.assertTrue(set(r["pareto_front"]).issubset({"A", "B", "C"}))
        self.assertGreaterEqual(len(r["pareto_front"]), 1)

    def test_dominated_scenario_has_reason(self):
        r = self._eval(REQ_HUGE)
        for s in r["scenarios"]:
            if s["dominated"]:
                self.assertIn("支配", s["reason"])

    def test_recommended_is_on_front(self):
        for req in (REQ_LOOSE, REQ_TIGHT, REQ_HUGE):
            r = self._eval(req)
            self.assertIn(r["recommended"]["code"], r["pareto_front"])
            self.assertIn("决定权在用户", r["recommended"]["note"])

    def test_cost_model_is_recorded(self):
        r = self._eval(REQ_LOOSE)
        for key in ("overtime_per_min", "penalty_per_day", "margin_per_unit"):
            self.assertIn(key, r["cost_model"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
