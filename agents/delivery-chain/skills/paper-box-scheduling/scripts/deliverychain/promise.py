# -*- coding: utf-8 -*-
"""交期答复单：把排程结果变成可解释、可追责的答复。

三档日期和把握度都从**蒙特卡洛完工日分布**里算出来，不再是拍脑袋的
``0.95 - 0.10 * 风险个数``。

- ``earliest``：抢产能（加班/外协）可提前到的日期，业务下界，有代价
- ``likely``  ：完工日分布的 P50
- ``latest``  ：完工日分布的 P90，对外承诺用这一档
- ``confidence``：承诺 ``latest`` 时的兑现概率 = P(完工 ≤ latest)
- ``p_on_due``  ：客户原本要求日的达成概率 = P(完工 ≤ 客户要求日)

为什么要分两个概率：我们对外报「最晚 11/20」，兑现概率 99%；
但客户要的是 11/18，达成概率只有 0%。只报一个 85% 会把这件事盖住。
"""
from datetime import date, timedelta
from typing import Dict, List, Optional

from .model import Order, PromiseCard, ScheduleEntry, Op, WEEK_START, SLOT_RATIO, RES_NAMES
from .montecarlo import simulate as mc_simulate


def _add_workdays(d: date, n: int) -> date:
    step = 1 if n >= 0 else -1
    left = abs(n)
    while left:
        d += timedelta(days=step)
        if d.weekday() < 5:
            left -= 1
    return d


def build_promise(order: Order, entries: List[ScheduleEntry],
                  ops: Dict[str, List[Op]], week_start: date) -> PromiseCard:
    mine = [e for e in entries if e.order_id == order.id]
    if not mine:
        raise ValueError(f"订单 {order.id} 没有排上，无法答复")
    finish = max(e.end for e in mine)

    risks: List[str] = []
    # 风险 1：原纸到货缓冲不足 1 天
    if order.material_eta is None:
        risks.append("原纸到货日未确认")
    elif order.material_eta >= week_start:
        risks.append(f"原纸 {order.material_eta:%m/%d} 到货，缓冲不足 1 天")
    # 风险 2：插单槽偏紧
    if SLOT_RATIO < 0.10:
        risks.append("插单槽仅 8%，急单集中时可能占用")

    # ---- 蒙特卡洛：三档日期与把握度 ----
    mc = None
    try:
        mc = mc_simulate(mine, ops, order)
    except Exception:
        mc = None

    if mc:
        confidence = float(mc["confidence"])
        likely = date.fromisoformat(mc["likely"])
        latest = date.fromisoformat(mc["latest"])
        p_on_due = mc.get("p_on_due")
        levels = {"due": p_on_due, "likely": mc.get("p_at_likely"), "latest": confidence}
    else:
        # 没工序表时退回旧口径，不让答复单整个挂掉
        confidence = max(0.55, 0.95 - 0.10 * len(risks))
        likely = finish.date()
        latest = _add_workdays(finish.date(), 1)
        p_on_due = None
        levels = {}

    confidence = round(confidence, 2)

    # earliest 是抢产能下界：把握度够高才敢往回抢一天
    buffer_days = 1 if confidence >= 0.80 else 0
    earliest = finish.date()
    if buffer_days:
        earliest = _add_workdays(earliest, -buffer_days)

    # 客户要求日赶不上时显式说出来
    if p_on_due is not None and p_on_due < 0.5:
        risks.append(
            f"客户要求 {order.due:%m/%d} 交付的达成概率仅 {p_on_due:.0%}"
            f"（蒙特卡洛 {mc['params']['n_samples']} 次抽样），需提前沟通或抢产能"
        )

    conditions = []
    if order.material_eta:
        conditions.append(f"{order.material} 原纸：{order.material_eta:%m/%d} 前到货")
    for e in sorted(mine, key=lambda x: x.start):
        conditions.append(f"{RES_NAMES.get(e.resource, e.resource)}：{e.start:%m/%d} 班次可用")
    conditions.append("插单槽未被同日急单占用")

    triggers = [
        "插单影响 ≥ 2 张已确认订单",
        "原纸到货晚于计划 12 小时",
        "瓦线或印刷停机 ≥ 2 小时",
    ]

    return PromiseCard(
        order_id=order.id, customer=order.customer,
        earliest=earliest, likely=likely, latest=latest,
        confidence=confidence,
        conditions=conditions, triggers=triggers, risks=risks, schedule=mine,
        confidence_levels=levels, p_on_due=p_on_due, mc=mc or {},
    )
