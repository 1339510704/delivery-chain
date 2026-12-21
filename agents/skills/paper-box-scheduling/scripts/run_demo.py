# -*- coding: utf-8 -*-
"""交付链原型入口：跑一张订单，输出交期答复单与甘特图。

用法：
    python run_demo.py
    python run_demo.py --order 20261100187
    python run_demo.py --selftest
"""
import argparse
import json
import os
import sys
from datetime import date

from deliverychain.model import (load_orders, load_resources, load_routing, build_ops,
                          WEEK_START, business_days)
from deliverychain.rough import feasible_window, weekly_load, week_capacity
from deliverychain.fine import schedule_bottlenecks
from deliverychain.promise import build_promise
from deliverychain.render import render

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
OUT = os.path.join(BASE, "out")

def run(order_id: str) -> dict:
    orders = load_orders(os.path.join(DATA, "orders.csv"))
    resources = load_resources(os.path.join(DATA, "resources.csv"))
    routing = load_routing(os.path.join(DATA, "routing.csv"))
    ops = build_ops(orders, routing)

    target = next((o for o in orders if o.id == order_id), None)
    if target is None:
        raise SystemExit(f"找不到订单 {order_id}")

    window, ratios = feasible_window(target, orders, ops, resources, WEEK_START)
    entries, usage = schedule_bottlenecks(orders, ops, resources, WEEK_START)
    card = build_promise(target, entries, ops, WEEK_START)

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "promise_card.json"), "w", encoding="utf-8") as f:
        json.dump(card.to_dict(), f, ensure_ascii=False, indent=2)
    render(card, target, resources, usage, WEEK_START, os.path.join(OUT, "promise_card.html"))

    # 控制台摘要
    print("=" * 62)
    print(f"订单 {target.id}  项目号 {target.project_no}  {target.customer}  {target.qty:,} 只  {target.flute} 楞")
    print(f"要求交期 {target.due}  状态 {target.status}")
    print("-" * 62)
    print(f"粗排：可行周 {window:%m/%d} 起", "  ".join(f"{k} 负荷 {v:.0%}" for k, v in ratios.items()))
    for e in card.schedule:
        print(f"细排：{e.resource}  {e.start:%m/%d %H:%M} - {e.end:%m/%d %H:%M}")
    print(f"答复：最早 {card.earliest:%m/%d} / 最可能 {card.likely:%m/%d} / 最晚 {card.latest:%m/%d}")
    print(f"把握度 {card.confidence:.0%}")
    for c in card.conditions:
        print(f"  前提：{c}")
    for r in card.risks:
        print(f"  风险：{r}")
    print("-" * 62)
    print(f"输出：{os.path.join(OUT, 'promise_card.json')}")
    print(f"      {os.path.join(OUT, 'promise_card.html')}")
    print("=" * 62)
    return card.to_dict()

def selftest() -> None:
    d = run("20261100187")
    assert d["likely"] == "2026-11-19", d["likely"]
    assert d["earliest"] == "2026-11-18", d["earliest"]
    assert d["latest"] == "2026-11-20", d["latest"]
    # 把握度来自蒙特卡洛，不再是拍脑袋的 0.85
    assert abs(d["confidence"] - 0.99) < 1e-6, d["confidence"]
    # 三档日期的兑现概率必须单调不减：要求日 <= 最可能 <= 最晚
    lv = d["confidence_levels"]
    assert lv["due"] <= lv["likely"] <= lv["latest"] + 1e-9, lv
    assert d["p_on_due"] == 0.0, d["p_on_due"]
    assert d["mc"]["method"] == "monte_carlo_lognormal", d["mc"]
    assert os.path.exists(os.path.join(OUT, "promise_card.html"))
    print("SELFTEST OK")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--order", default="20261100187")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
    else:
        run(a.order)
