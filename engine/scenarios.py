# -*- coding: utf-8 -*-
"""插单三方案：真跑引擎算代价，再用 Pareto 支配挑出该摆给用户的选项。

问题
----
异常专家以前给三个方案，代价是写死的文字（"约 6800 元"），没有算。
用户凭什么信这个数？评委会问"你怎么知道是 6800"。

现在改成**真算**：把同一张插单按三种方式各排一遍，比对每个受影响订单的交期变化，
再套成本模型折算成钱。

三个方案
--------
A 保交期（插单优先排，其他订单让位，缺口用加班补）
B 降级排队（插单排最后，急单自己晚交）
C 拒单（不排，损失这单的毛利）

多目标
------
每个方案给两个数：**受影响订单总推迟天数** 和 **额外成本（元）**。
两个都越小越好，于是有了 **Pareto 支配**：

    方案 X 支配 Y  <=>  X 在两个目标上都不差，且至少一个更好

被支配的方案不该摆给用户——它明确不如别人。留下的叫 **Pareto 前沿**，
用户只在前沿上选。这比"给三个选项，推荐一个"讲得清：**推荐就是前沿上最合口味那个点。**
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional, Sequence

from .model import Order, Resource, Op, ScheduleEntry, build_ops
from .fine import schedule_bottlenecks


# ---------- 成本模型（可按工厂财务口径校准） ----------
@dataclass
class CostModel:
    """钱从哪来。每个字段都能换成工厂自己的财务口径。"""

    overtime_per_min: float = 16.0        # 加班费 元/分钟（瓦线夜班 420 分钟 ≈ 6720 元）
    penalty_per_day: float = 2000.0       # 已确认订单每推迟一天赔多少
    margin_per_unit: float = 0.35         # 单只毛利，用于算拒单损失
    goodwill_per_day: float = 800.0       # 新单推迟一天的客户关系成本
    material_release_value: float = 0.0   # 拒单释放的物料可回收价值


@dataclass
class Scenario:
    code: str
    name: str
    slip_days: float          # 受影响订单总推迟天数（加权）
    cost: float               # 额外成本（元）
    details: Dict = field(default_factory=dict)
    dominated: bool = False
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "code": self.code, "name": self.name,
            "slip_days": round(self.slip_days, 2),
            "cost": round(self.cost, 2),
            "dominated": self.dominated,
            "reason": self.reason,
            "details": self.details,
        }


def _finish_map(entries: Sequence[ScheduleEntry]) -> Dict[str, date]:
    out: Dict[str, date] = {}
    for e in entries:
        d = e.end.date()
        if e.order_id not in out or d > out[e.order_id]:
            out[e.order_id] = d
    return out


def _make_insert_order(req: dict) -> Order:
    """把一张插单请求变成一个标准 Order。"""
    return Order(
        id=req.get("id") or "INSERT-1",
        customer=req.get("customer", "插单客户"),
        product=req.get("product", "插单产品"),
        print_type=req.get("print_type", "water"),
        project_no=req.get("project_no", "10"),
        qty=int(req["qty"]),
        ups=int(req.get("ups", 1)),
        unfold_mm=int(req.get("unfold_mm", 800)),
        flute=req.get("flute", "B"),
        material=req.get("material", "120+120+120"),
        colors=int(req.get("colors", 2)),
        due=date.fromisoformat(req["due"]),
        priority=int(req.get("priority", 9)),
        status="new",
        material_eta=date.fromisoformat(req["material_eta"]) if req.get("material_eta") else None,
    )


def evaluate(orders: List[Order], resources: Dict[str, Resource],
             routing: Dict[str, dict], week_start: date,
             insert_req: dict, costs: Optional[CostModel] = None,
             horizon_days: int = 5) -> dict:
    """把一张插单按三种方式各排一遍，给出代价与 Pareto 前沿。"""
    costs = costs or CostModel()
    insert = _make_insert_order(insert_req)

    # 基线：不含插单
    ops0 = build_ops(orders, routing)
    # 基线、方案 A、方案 B 必须用同一套排程器，否则三个数没法比。
    # 这里统一开 split_ops：插单常常是大单，不让跨天就会把「排得进」误判成「排不进」。
    base_entries, base_usage = schedule_bottlenecks(orders, ops0, resources, week_start,
                                                    horizon_days, split_ops=True)
    base_finish = _finish_map(base_entries)
    # 基线各机台的剩余产能，用来判断插单要不要靠加班才排得进去
    spare: Dict[str, float] = {}
    for code, rows in (base_usage or {}).items():
        spare[code] = sum(float(r.get("remaining") or 0) for r in rows)

    # ---- 方案 A：插单优先排，其他订单让位，缺口靠加班补 ----
    # 调度器排序键是 (已确认?, 交期, -优先级)：交期比优先级权重高。
    # 插单的交期通常是最晚的那个，直接排进去它一定垫底——只调 priority 没用。
    # 所以要「优先」就得把它参与排序的交期拉到本周第一天（真实要求日另外记着，
    # 算推迟天数时仍用 insert.due）。老版本没做这一步，A 和 B 算出一样的结果，
    # 「插单优先」是句空话。
    insert_first = Order(**{**insert.__dict__, "due": week_start, "priority": 99})
    ops_a = build_ops(orders + [insert_first], routing)
    a_entries, _ = schedule_bottlenecks(orders + [insert_first], ops_a, resources,
                                        week_start, horizon_days, split_ops=True)
    a_finish = _finish_map(a_entries)
    a_slip_total = 0.0
    a_affected = []
    for o in orders:
        before = base_finish.get(o.id)
        after = a_finish.get(o.id)
        if before and after and after > before:
            d = (after - before).days
            a_slip_total += d * (2.0 if o.status == "confirmed" else 1.0)
            a_affected.append({"order_id": o.id, "old": before.isoformat(),
                               "new": after.isoformat(), "slip_days": d,
                               "confirmed": o.status == "confirmed"})
    # 加班量 = 插单超出基线剩余产能的那部分分钟数。
    # 基线有空余产能时插单直接排进去，不需要加班——这才是真实的算法，
    # 按插单全部工时收加班费会算出虚高的代价。
    insert_ops = ops_a.get(insert.id, [])
    overtime_min = 0.0
    spare_left = dict(spare)
    for op in insert_ops:
        room = spare_left.get(op.resource, 0.0)
        overflow = max(0.0, op.minutes - room)
        overtime_min += overflow
        spare_left[op.resource] = max(0.0, room - op.minutes)
    overtime_min = round(overtime_min, 1)
    a_cost = overtime_min * costs.overtime_per_min
    # 已确认订单若仍被推迟，还要赔违约
    a_cost += sum(x["slip_days"] for x in a_affected if x["confirmed"]) * costs.penalty_per_day
    sc_a = Scenario("A", "保交期（插单优先，加班补缺口）", a_slip_total, a_cost,
                    details={"affected": a_affected, "overtime_min": overtime_min,
                             "insert_finish": (a_finish.get(insert.id).isoformat()
                                               if a_finish.get(insert.id) else None)})

    # ---- 方案 B：插单排最后 ----
    # 调度器按 EDD 排序，交期最早的排最前。要把它压到最后，
    # 就把它的排序用交期推远（不是改它的真实要求日，真实要求日还要用来算推迟）。
    far_due = week_start + timedelta(days=120)
    insert_late = Order(**{**insert.__dict__, "due": far_due, "priority": 0, "status": "new"})
    ops_b = build_ops(orders + [insert_late], routing)
    b_entries, _ = schedule_bottlenecks(orders + [insert_late], ops_b, resources,
                                        week_start, horizon_days, split_ops=True)
    b_finish = _finish_map(b_entries)
    b_slip_total = 0.0
    b_affected = []
    for o in orders:
        before = base_finish.get(o.id)
        after = b_finish.get(o.id)
        if before and after and after > before:
            d = (after - before).days
            b_slip_total += d * (2.0 if o.status == "confirmed" else 1.0)
            b_affected.append({"order_id": o.id, "old": before.isoformat(),
                               "new": after.isoformat(), "slip_days": d,
                               "confirmed": o.status == "confirmed"})
    insert_finish = b_finish.get(insert.id)
    # 推迟天数按真实要求日算，不按推远后的排序日算
    if insert_finish:
        insert_slip = (insert_finish - insert.due).days
    else:
        # 排不进 5 天视界 = 最坏情况，不能当 0 天处理。
        # 按视界最后一天之后算，并额外记一次失单损失。
        horizon_end = week_start + timedelta(days=horizon_days + 2)
        while horizon_end.weekday() >= 5:
            horizon_end += timedelta(days=1)
        insert_slip = max(1, (horizon_end - insert.due).days)
    b_cost = sum(x["slip_days"] for x in b_affected if x["confirmed"]) * costs.penalty_per_day
    if insert_slip and insert_slip > 0:
        b_cost += insert_slip * costs.goodwill_per_day
        b_slip_total += insert_slip
    if not insert_finish:
        # 排不进就是交不出去，这单的毛利也算没了
        b_cost += insert.qty * costs.margin_per_unit
    sc_b = Scenario("B", "降级排队（插单排最后）", b_slip_total, b_cost,
                    details={"affected": b_affected,
                             "insert_finish": insert_finish.isoformat() if insert_finish else None,
                             "insert_slip_days": insert_slip,
                             "unschedulable": insert_finish is None})

    # ---- 方案 C：拒单 ----
    lost = insert.qty * costs.margin_per_unit
    c_cost = max(0.0, lost - costs.material_release_value)
    sc_c = Scenario("C", "拒单（释放物料预留）", 0.0, c_cost,
                    details={"qty": insert.qty, "lost_margin": round(lost, 2),
                             "material_released": costs.material_release_value})

    scenarios = [sc_a, sc_b, sc_c]
    _mark_dominated(scenarios)

    front = [s for s in scenarios if not s.dominated]
    return {
        "insert": {"id": insert.id, "qty": insert.qty, "due": insert.due.isoformat()},
        "baseline_finish": {k: v.isoformat() for k, v in base_finish.items()},
        "scenarios": [s.to_dict() for s in scenarios],
        "pareto_front": [s.code for s in front],
        "recommended": _recommend(front),
        "cost_model": costs.__dict__,
        "method": "reschedule_x3 + pareto_dominance",
    }


def _mark_dominated(scenarios: List[Scenario]) -> None:
    """标记被支配的方案。

    X 支配 Y：两个目标都不差，且至少一个更好。
    被支配 = 明确不如别人，不该摆给用户。
    """
    for y in scenarios:
        for x in scenarios:
            if x is y:
                continue
            no_worse = (x.slip_days <= y.slip_days + 1e-9) and (x.cost <= y.cost + 1e-9)
            strictly_better = (x.slip_days < y.slip_days - 1e-9) or (x.cost < y.cost - 1e-9)
            if no_worse and strictly_better:
                y.dominated = True
                y.reason = f"被方案 {x.code} 支配：推迟 {x.slip_days:.1f} 天/成本 {x.cost:.0f} 元，两项目标都不差"
                break


def _recommend(front: List[Scenario]) -> Optional[dict]:
    """前沿上挑推荐项：已确认订单推迟的权重最高，其次看钱。"""
    if not front:
        return None
    best = min(front, key=lambda s: (s.slip_days * 10000 + s.cost, s.cost))
    return {"code": best.code, "name": best.name,
            "why": f"在 Pareto 前沿上，综合推迟 {best.slip_days:.1f} 天与成本 {best.cost:.0f} 元最低",
            "note": "供参考，决定权在用户"}
