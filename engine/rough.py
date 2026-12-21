# -*- coding: utf-8 -*-
"""粗排：按瓶颈周能力给可行窗口。

不是精确排程，回答两个问题：
1. 这一周瓶颈吃不吃得下？
2. 最早哪一周能接？
"""
from datetime import date, timedelta
from typing import Dict, List, Tuple
from .model import Order, Resource, Op, business_days, LOAD_RED_LINE

def week_capacity(resources: Dict[str, Resource], workdays: int = 5) -> Dict[str, int]:
    return {code: r.daily_minutes * workdays for code, r in resources.items() if r.bottleneck}

def weekly_load(orders: List[Order], ops: Dict[str, List[Op]],
                resources: Dict[str, Resource], week_start: date) -> Dict[str, int]:
    """统计某一周内（按交期落在该周）的瓶颈负荷。

    演示用简化：把订单负荷全部计入其交期所在周。
    真实系统按工序开始日分摊到周。
    """
    week_end = week_start + timedelta(days=4)
    load = {code: 0 for code, r in resources.items() if r.bottleneck}
    for o in orders:
        if not (week_start <= o.due <= week_end):
            continue
        for op in ops.get(o.id, []):
            if op.resource in load:
                load[op.resource] += op.minutes
    return load

def feasible_window(order: Order, all_orders: List[Order], ops: Dict[str, List[Op]],
                    resources: Dict[str, Resource], week_start: date,
                    horizon_weeks: int = 3) -> Tuple[date, Dict[str, float]]:
    """返回最早可行周与该周负荷率。"""
    base = [o for o in all_orders if o.id != order.id]
    cap = week_capacity(resources)
    for w in range(horizon_weeks):
        ws = week_start + timedelta(weeks=w)
        # 询单加入该周
        probe = base + [Order(**{**order.__dict__, "due": ws + timedelta(days=4)})]
        load = weekly_load(probe, ops, resources, ws)
        ratios = {k: round(load[k] / cap[k], 3) for k in cap}
        if all(ratios[k] <= LOAD_RED_LINE for k in ratios):
            return ws, ratios
    last = week_start + timedelta(weeks=horizon_weeks - 1)
    return last, {k: 1.0 for k in cap}
