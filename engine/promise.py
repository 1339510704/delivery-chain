# -*- coding: utf-8 -*-
"""交期答复单：把排程结果变成可解释、可追责的答复。

答复日期 = 计划完成时间 + 动态缓冲；
缓冲来自风险项，风险项同时决定把握度。
"""
from datetime import date, timedelta
from typing import Dict, List, Optional

from .model import Order, PromiseCard, ScheduleEntry, Op, WEEK_START, SLOT_RATIO, RES_NAMES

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

    confidence = max(0.55, 0.95 - 0.10 * len(risks))
    # RSI SkillCallOperator：生效规则在每次答复时自动合并（对应方案 5.1 on_before_call）
    rule_notes: List[str] = []
    seen_rules = set()
    for rule in active_rules or []:
        # 相同规则只生效一次（EvolutionStore 可能累积多版本同内容规则）
        if rule in seen_rules:
            continue
        seen_rules.add(rule)
        # 替代料场景：订单使用多层瓦楞原纸（B/C楞均存在替代克重方案）
        is_substitute_scenario = bool(order.material) and "+" in order.material
        if "替代料" in rule and "8%" in rule and is_substitute_scenario:
            confidence = max(0.55, confidence - 0.08)
            rule_notes.append(f"RSI规则生效：{rule}（把握度 -8%）")
    confidence = round(confidence, 2)
    buffer_days = 1 if confidence >= 0.80 else 0
    earliest = finish.date()
    if buffer_days:
        earliest = _add_workdays(earliest, -buffer_days)
    latest = _add_workdays(finish.date(), 1)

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
        earliest=earliest, likely=finish.date(), latest=latest,
        confidence=round(confidence, 2),
        conditions=conditions + rule_notes, triggers=triggers,
        risks=risks + rule_notes, schedule=mine,
    )
