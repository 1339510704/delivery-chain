# -*- coding: utf-8 -*-
"""CP-SAT 下界单测：证明模拟退火解的最优性，并量化排列约束的代价。

锁住三件事：
1. 建模正确性 —— 用手算得出的小算例对目标函数值（换型、延误、makespan 都算对）
2. perm 模式下 CP-SAT 最优值 == 模拟退火的成本（退火没有搜索损失）
3. relaxed 模式的最优值 ≤ perm 模式（放开的模型只能更优，方向不能反）
"""
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.model import (load_orders, load_resources, load_routing, build_ops,
                          business_days)
from engine.optimizer import Job, build_jobs, day_capacity, optimize
from engine.cpsat_bound import solve_lower_bound, compare, SCALE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
WEEK_START = date(2026, 11, 16)          # 周一，保证 days[2]-days[0] = 2 天


def _demo():
    orders = load_orders(os.path.join(DATA, "orders.csv"))
    resources = load_resources(os.path.join(DATA, "resources.csv"))
    routing = load_routing(os.path.join(DATA, "routing.csv"))
    ops = build_ops(orders, routing)
    caps = {c: day_capacity(r) for c, r in resources.items() if r.bottleneck}
    days = business_days(WEEK_START, 10)
    jobs = build_jobs(orders, ops, routing)
    return orders, resources, routing, ops, caps, days, jobs


class TestModeling(unittest.TestCase):
    """手算小算例：目标函数的每一项都要对得上。"""

    def test_single_job_setup_and_makespan(self):
        # 1 单 1 序：换型 30 分钟 + 加工 100 分钟
        # 期望 = 1×30（换型）+ 0.3×130/480（makespan）
        job = Job("A", date(2026, 12, 1), 3, "new",
                  [("W1", 100, 30, "flute:B")], 1000)
        days = business_days(WEEK_START, 10)
        r = solve_lower_bound([job], days, {"W1": 441}, time_limit=20)
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["proven"], "单工序问题必须秒证最优")
        self.assertAlmostEqual(r["objective"], 30 + 0.3 * 130 / 480, places=2)

    def test_tardiness_weighted_by_status(self):
        # 1 单，加工 960 分钟（2 天），第 0 天到期 → 延误 2 天
        # 期望 = 100×2（普通单延误）+ 0.3×960/480（makespan）+ 80×2（最大延误）
        job = Job("B", business_days(WEEK_START, 10)[0], 3, "new",
                  [("W1", 960, 0, "flute:B")], 1000)
        days = business_days(WEEK_START, 10)
        r = solve_lower_bound([job], days, {"W1": 441}, time_limit=20)
        self.assertTrue(r["ok"], r)
        expected = 100 * 2 + 0.3 * 960 / 480 + 80 * 2
        self.assertAlmostEqual(r["objective"], expected, places=2)

    def test_empty_jobs_rejected(self):
        r = solve_lower_bound([], business_days(WEEK_START, 10), {"W1": 441})
        self.assertFalse(r["ok"])
        self.assertIn("没有可排的订单", r["reason"])

    def test_scale_is_exact_for_makespan_weight(self):
        # 0.3/480 必须能被 SCALE 整除，否则整数求解会有截断误差
        self.assertEqual(int(round(0.3 / 480 * SCALE)), 300)


class TestAgainstAnnealing(unittest.TestCase):
    """真演示订单：退火解必须被证明是最优，且排列约束的代价要算得出来。"""

    @classmethod
    def setUpClass(cls):
        (cls.orders, cls.resources, cls.routing, cls.ops,
         cls.caps, cls.days, cls.jobs) = _demo()
        cls.opt = optimize(cls.orders, cls.ops, cls.resources, WEEK_START,
                           horizon_days=10, iters=6000, routing=cls.routing)
        cls.sa_cost = cls.opt["metrics"]["cost"]
        cls.perm = solve_lower_bound(cls.jobs, cls.days, cls.caps,
                                     time_limit=60, mode="perm")
        cls.relaxed = solve_lower_bound(cls.jobs, cls.days, cls.caps,
                                        time_limit=60, mode="relaxed")

    def test_perm_bound_is_proven(self):
        self.assertTrue(self.perm["ok"], self.perm)
        self.assertTrue(self.perm["proven"], "perm 模式必须能证最优")
        self.assertEqual(self.perm["mode"], "perm")

    def test_annealing_is_optimal_in_its_own_space(self):
        # 核心断言：退火的解就是 perm 解空间的全局最优，搜索损失为 0。
        # 容差 0.05 是因为 metrics.cost 只保留 1 位小数。
        self.assertLessEqual(self.sa_cost, self.perm["objective"] + 0.05)
        self.assertAlmostEqual(self.sa_cost, self.perm["objective"], places=1)

    def test_relaxed_is_not_worse(self):
        self.assertTrue(self.relaxed["ok"], self.relaxed)
        self.assertLessEqual(self.relaxed["objective"], self.perm["objective"] + 1e-6)

    def test_compare_reports_zero_gap(self):
        cmp_ = compare(self.sa_cost, self.perm)
        self.assertIsNotNone(cmp_)
        self.assertEqual(cmp_["gap_upper"], 0.0)
        self.assertIn("最优", cmp_["verdict"])

    def test_compare_gap_math(self):
        cmp_ = compare(120.0, {"ok": True, "bound": 100.0, "proven": False})
        self.assertAlmostEqual(cmp_["gap_upper"], 0.2, places=4)
        self.assertEqual(cmp_["gap_pct"], "20.00%")


if __name__ == "__main__":
    unittest.main(verbosity=2)
