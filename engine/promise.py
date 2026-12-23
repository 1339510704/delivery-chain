# -*- coding: utf-8 -*-
"""交期答复单：把排程结果变成可解释、可追责的答复。

答复日期 = 计划完成时间 + 动态缓冲；
缓冲来自风险项，风险项同时决定把握度。
"""
from datetime import date, timedelta
from typing import Dict, List, Optional

from .model import Order, PromiseCard, ScheduleEntry, Op, WEEK_START, SLOT_RATIO, RES_NAMES
from .montecarlo import simulate as mc_simulate, explain as mc_explain

def _add_workdays(d: date, n: int) -> date:
    step = 1 if n >= 0 else -1
    left = abs(n)
    while left:
        d += timedelta(days=step)
        if d.weekday() < 5:
            left -= 1
    return d

def build_promise(order: Order, entries: List[ScheduleEntry],
                  ops: Dict[str, List[Op]], week_start: date,
                  active_rules: Optional[List[str]] = None) -> PromiseCard:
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

    # ---- 把握度与三档日期：从蒙特卡洛完工日分布里算，不再拍脑袋 ----
    # 旧做法 confidence = 0.95 - 0.10*风险个数，跟订单大小、机台稳定性、
    # 原纸到没到都没关系，也看不出「这个订单其实赶不上要求日」。
    mc = None
    try:
        mc = mc_simulate(mine, ops, order)
    except Exception:
        mc = None  # 没工序表时退回旧口径，不让答复单整个挂掉

    if mc:
        confidence = float(mc["confidence"])
        likely = date.fromisoformat(mc["likely"])
        latest = date.fromisoformat(mc["latest"])
        p_on_due = mc.get("p_on_due")
        levels = {
            "due": p_on_due,
            "likely": mc.get("p_at_likely"),
            "latest": confidence,
        }
    else:
        confidence = max(0.55, 0.95 - 0.10 * len(risks))
        likely = finish.date()
        latest = _add_workdays(finish.date(), 1)
        p_on_due = None
        levels = {}

    # RSI SkillCallOperator：生效规则在每次答复时自动合并（对应方案 5.1 on_before_call）
    rule_notes: List[str] = []
    seen_rules = set()
    for rule in active_rules or []:
        # 相同规则只生效一次（EvolutionStore 可能累积多版本同内容规则）
        if rule in seen_rules:
            continue
        seen_rules.add(rule)
        # 替代料场景：五层及以上瓦楞才有替代克重方案（见 Order.is_substitute_material）
        is_substitute_scenario = bool(getattr(order, "is_substitute_material", False))
        if "替代料" in rule and "8%" in rule and is_substitute_scenario:
            confidence = max(0.55, confidence - 0.08)
            rule_notes.append(f"RSI规则生效：{rule}（把握度 -8%）")
    confidence = round(confidence, 2)
    buffer_days = 1 if confidence >= 0.80 else 0
    earliest = finish.date()
    if buffer_days:
        earliest = _add_workdays(earliest, -buffer_days)

    # 客户要求日赶不上时，必须显式说出来，不能只报一个好看的把握度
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
        confidence=round(confidence, 2),
        conditions=conditions + rule_notes, triggers=triggers,
        risks=risks + rule_notes, schedule=mine,
        confidence_levels=levels, p_on_due=p_on_due,
        mc=mc or {},
    )
