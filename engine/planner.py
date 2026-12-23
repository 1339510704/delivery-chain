# -*- coding: utf-8 -*-
"""Leader 动态规划器：按订单特征生成不同的 Agent 执行链，并保留上下文。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def plan_for_order(o: Any, active_rules: Optional[List[str]] = None) -> Dict[str, Any]:
    active_rules = active_rules or []
    steps, skipped = [], []

    def add(agent, reason):
        steps.append({"seq": len(steps) + 1, "agent": agent, "reason": reason})

    def skip(agent, reason):
        skipped.append({"agent": agent, "reason": reason})

    add("总管", "接单，按订单特征动态规划执行链")
    add("接单", "校验字段完整性、识别急单/新客户")

    # 新客户：读数据里的 customer_type（旧实现判断客户名含「新客户」三字，
    # 演示数据里永远不命中，商务审批只能靠大单兜底）
    is_new = bool(getattr(o, "is_new_customer", False)) or "新客户" in (o.customer or "")
    big_order = (o.qty or 0) >= 100000
    if is_new or big_order:
        why = []
        if is_new:
            why.append("新客户")
        if big_order:
            why.append(f"大单 {o.qty:,} 只")
        add("商务审批", " / ".join(why) + "，需核对账期与折扣权限")
    else:
        skip("商务审批", "老客户常规数量，沿用已审批条款")

    if (o.colors or 0) >= 4 or big_order:
        add("价格", f"{(o.colors or 0)} 色印刷 / 数量 {o.qty:,}，需重算损耗与毛利")
    else:
        skip("价格", f"{(o.colors or 0)} 色常规印刷，套用标准价")

    material_risk = False
    eta = getattr(o, "material_eta", None)
    if eta and eta > o.due:
        material_risk = True
        reason = f"原纸预计 {eta.isoformat()} 到货，晚于客户交期"
    elif getattr(o, "is_substitute_material", False):
        material_risk = True
        reason = "使用替代料，需确认替代方案与损耗率"
    if material_risk:
        add("物料", reason + "，展开 MRP 并给出齐套结论")
    else:
        skip("物料", "原纸齐套，无需展开 MRP")

    add("排程", "RCCP 粗排 + 工序级有限产能排程 + 模拟退火")
    add("答复", "生成三档交期与可拆解的把握度")

    if (o.priority or 0) >= 4 or material_risk:
        add("异常", "急单/物料风险，预置 HOTS 升级通道")
    else:
        skip("异常", "无异常信号，不占用升级通道")

    add("审计", "全链路留痕，支持回放")

    return {
        "steps": steps,
        "skipped": skipped,
        "dag": " → ".join(s["agent"] for s in steps),
        "step_count": len(steps),
        "skip_count": len(skipped),
        "dynamic": True,
        "context": {
            "scope": "org=delivery, user=planner, session=demo",
            "active_rules": list(active_rules),
            "rule_count": len(active_rules),
            "note": (f"引用 {len(active_rules)} 条生效 RSI 规则参与本次答复"
                     if active_rules else "当前无生效规则，使用基准把握度"),
            "history": (f"同一客户 {o.customer} 的历史答复与偏差信号由 agent-memory 检索，"
                        "命中结果见「自演进 RSI」视图"),
        },
    }
