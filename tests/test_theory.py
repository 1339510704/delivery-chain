# -*- coding: utf-8 -*-
"""理论层单测：蒙特卡洛交期承诺 + 排队论红线依据。

覆盖两件事：
1. 蒙特卡洛出来的分布是自洽的（分位数单调、概率归一、同种子可复现）
2. 排队论公式算出来的红线数字对得上（85% → 5.67 倍，95% → 19 倍）
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.model import (load_orders, load_resources, load_routing, build_ops,
                          WEEK_START)
from engine.fine import schedule_bottlenecks
from engine.promise import build_promise
from engine.montecarlo import MCConfig, simulate, explain, validate
from engine.theory import (kingman_wait, wait_inflation, red_line_table,
                           utilization_for_wait_budget, justify_red_line,
                           littles_law, check_littles_law)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")


def _fixture():
    orders = load_orders(os.path.join(DATA, "orders.csv"))
    resources = load_resources(os.path.join(DATA, "resources.csv"))
    routing = load_routing(os.path.join(DATA, "routing.csv"))
    ops = build_ops(orders, routing)
    entries, _ = schedule_bottlenecks(orders, ops, resources, WEEK_START)
    return orders, resources, routing, ops, entries


class TestQueueingTheory(unittest.TestCase):
    """排队论：给 85% 负荷红线找数学依据。"""

    def test_wait_inflation_85_percent(self):
        # Kingman 的 ρ/(1-ρ)：0.85/0.15 = 5.6667
        self.assertAlmostEqual(wait_inflation(0.85), 5.666666, places=4)

    def test_wait_inflation_90_and_95(self):
        self.assertAlmostEqual(wait_inflation(0.90), 9.0, places=4)
        self.assertAlmostEqual(wait_inflation(0.95), 19.0, places=4)

    def test_wait_inflation_diverges_at_full_load(self):
        # 利用率到 100% 系统不稳定，等待时间发散
        self.assertIsNone(wait_inflation(1.0))
        self.assertIsNone(wait_inflation(1.2))
        self.assertIsNone(kingman_wait(1.0))

    def test_wait_inflation_monotone(self):
        # 利用率越高，等待膨胀越大，必须单调
        vals = [wait_inflation(r) for r in (0.5, 0.7, 0.8, 0.85, 0.9, 0.95)]
        self.assertEqual(vals, sorted(vals))

    def test_kingman_wait_scales_with_variability(self):
        # 变异越大，等待越长
        low = kingman_wait(0.85, cv_arrival=0.5, cv_service=0.2)
        high = kingman_wait(0.85, cv_arrival=1.5, cv_service=0.6)
        self.assertGreater(high, low)

    def test_red_line_table_marks_85(self):
        rows = red_line_table()
        marked = [r["utilization"] for r in rows if r["is_red_line"]]
        self.assertEqual(marked, [0.85])

    def test_utilization_for_wait_budget_is_inverse(self):
        # 反算出的利用率，代回去应该刚好卡在预算上
        budget = 200.0
        rho = utilization_for_wait_budget(budget)
        self.assertIsNotNone(rho)
        self.assertLess(rho, 1.0)
        self.assertAlmostEqual(kingman_wait(rho), budget, places=4)

    def test_justify_red_line_statement(self):
        j = justify_red_line()
        self.assertEqual(j["red_line"], 0.85)
        self.assertIn("Kingman", j["source"])
        # 预留 8% 插单槽后有效利用率 0.85*0.92 = 0.782
        self.assertAlmostEqual(j["effective_utilization_with_slot"], 0.782, places=4)
        self.assertIn("5.7", j["statement"])

    def test_littles_law(self):
        # L = λW => W = L/λ
        self.assertAlmostEqual(littles_law(wip=120, throughput_per_day=40), 3.0)
        self.assertIsNone(littles_law(wip=120, throughput_per_day=0))

    def test_check_littles_law_flags_deviation(self):
        ok = check_littles_law(wip=120, throughput_per_day=40, observed_cycle_days=3.2)
        self.assertTrue(ok["ok"])
        bad = check_littles_law(wip=120, throughput_per_day=40, observed_cycle_days=8.0)
        self.assertFalse(bad["ok"])


class TestMonteCarloPromise(unittest.TestCase):
    """蒙特卡洛：三档日期和把握度都从完工日分布里算。"""

    @classmethod
    def setUpClass(cls):
        cls.orders, cls.resources, cls.routing, cls.ops, cls.entries = _fixture()
        cls.target = next(o for o in cls.orders if o.id == "20261100187")
        cls.mine = [e for e in cls.entries if e.order_id == cls.target.id]

    def test_result_is_self_consistent(self):
        res = simulate(self.mine, self.ops, self.target)
        self.assertEqual(validate(res), [])

    def test_quantiles_monotone(self):
        res = simulate(self.mine, self.ops, self.target)
        q = res["quantiles"]
        self.assertLessEqual(q["P10"], q["P50"])
        self.assertLessEqual(q["P50"], q["P90"])
        self.assertLessEqual(q["P90"], q["P95"])

    def test_histogram_normalized(self):
        res = simulate(self.mine, self.ops, self.target)
        self.assertAlmostEqual(sum(res["histogram"].values()), 1.0, places=3)

    def test_same_seed_reproducible(self):
        a = simulate(self.mine, self.ops, self.target, MCConfig(seed=7))
        b = simulate(self.mine, self.ops, self.target, MCConfig(seed=7))
        self.assertEqual(a["quantiles"], b["quantiles"])
        self.assertEqual(a["confidence"], b["confidence"])

    def test_different_seed_may_differ(self):
        # 换种子结果应落在同一量级，而不是完全跑飞
        a = simulate(self.mine, self.ops, self.target, MCConfig(seed=1))
        b = simulate(self.mine, self.ops, self.target, MCConfig(seed=2))
        self.assertLessEqual(abs(a["shift_mean"] - b["shift_mean"]), 0.2)

    def test_confidence_at_least_p_on_due(self):
        # 承诺日不早于客户要求日，所以承诺兑现率不可能低于要求日达成率
        res = simulate(self.mine, self.ops, self.target)
        self.assertGreaterEqual(res["confidence"] + 1e-9, res["p_on_due"])

    def test_params_recorded_for_reproducibility(self):
        res = simulate(self.mine, self.ops, self.target)
        p = res["params"]
        for key in ("n_samples", "seed", "cv", "material_delay_prob", "effective_minutes"):
            self.assertIn(key, p)
        self.assertEqual(res["method"], "monte_carlo_lognormal")

    def test_raises_without_entries(self):
        with self.assertRaises(ValueError):
            simulate([], self.ops, self.target)

    def test_explain_is_human_readable(self):
        res = simulate(self.mine, self.ops, self.target)
        lines = explain(res)
        self.assertTrue(any("蒙特卡洛" in l for l in lines))
        self.assertTrue(any("兑现概率" in l for l in lines))


class TestPromiseWithMonteCarlo(unittest.TestCase):
    """答复单接上蒙特卡洛之后的行为。"""

    @classmethod
    def setUpClass(cls):
        cls.orders, cls.resources, cls.routing, cls.ops, cls.entries = _fixture()
        cls.target = next(o for o in cls.orders if o.id == "20261100187")
        cls.card = build_promise(cls.target, cls.entries, cls.ops, WEEK_START)

    def test_three_dates_unchanged(self):
        # 换算法不能改业务承诺带：11/18 抢产能 / 11/19 最可能 / 11/20 最晚
        self.assertEqual(self.card.earliest.isoformat(), "2026-11-18")
        self.assertEqual(self.card.likely.isoformat(), "2026-11-19")
        self.assertEqual(self.card.latest.isoformat(), "2026-11-20")

    def test_confidence_comes_from_simulation(self):
        self.assertIn("monte_carlo_lognormal", self.card.mc.get("method", ""))
        # 承诺 11/20 的兑现概率
        self.assertGreaterEqual(self.card.confidence, 0.95)

    def test_levels_monotone(self):
        lv = self.card.confidence_levels
        self.assertLessEqual(lv["due"], lv["likely"] + 1e-9)
        self.assertLessEqual(lv["likely"], lv["latest"] + 1e-9)

    def test_due_date_miss_is_reported(self):
        # 客户要 11/18，排程落在 11/19，必须显式报风险，不能只给好看的把握度
        self.assertEqual(self.card.p_on_due, 0.0)
        self.assertTrue(any("达成概率" in r for r in self.card.risks))

    def test_to_dict_exposes_mc(self):
        d = self.card.to_dict()
        for key in ("confidence_levels", "p_on_due", "mc"):
            self.assertIn(key, d)
        self.assertEqual(d["mc"]["method"], "monte_carlo_lognormal")


if __name__ == "__main__":
    unittest.main(verbosity=2)
