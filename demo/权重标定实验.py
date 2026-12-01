# -*- coding: utf-8 -*-
"""调权重实验：已确认订单延误权重取多少，才能既优化整体又不牺牲老客户。"""
import sys, pathlib
SRC = pathlib.Path(r"E:\Desktop\Ai\04_参赛\华为创新智能体\delivery-chain\src")
sys.path.insert(0, str(SRC))
from engine.model import WEEK_START, load_orders, load_resources, load_routing, build_ops
from engine import optimizer as O

orders = load_orders(str(SRC / "data" / "orders.csv"))
res = load_resources(str(SRC / "data" / "resources.csv"))
routing = load_routing(str(SRC / "data" / "routing.csv"))
ops = build_ops(orders, routing)

for w in (500, 1000, 2000, 3000, 5000):
    O.WEIGHTS["confirmed"] = float(w)
    O._CACHE.clear()
    r = O.optimize(orders, ops, res, WEEK_START, routing=routing)
    m, b = r["metrics"], r["baseline"]["metrics"]
    print(f"confirmed_w={w:5d} | 总延误 {b['total_tardiness_days']:>4}->{m['total_tardiness_days']:>4}"
          f" | 已确认 {b['confirmed_tardiness_days']:>3}->{m['confirmed_tardiness_days']:>3}"
          f" | 急单 {b['urgent_tardiness_days']:>3}->{m['urgent_tardiness_days']:>3}"
          f" | 换型 {b['setup_minutes']:>3}->{m['setup_minutes']:>3}"
          f" | 准时率 {b['on_time_rate']:.2f}->{m['on_time_rate']:.2f}"
          f" | cost {m['cost']:.0f}")
