# -*- coding: utf-8 -*-
"""细排：只排瓶颈工序，按天找最早可插入时段。

规则：
- 交期优先（EDD），已确认订单先于询单；
- 同楞型相邻排，换楞加换型时间；
- 每天预留插单槽，不占满；
- 冻结区（前 2 天）的已确认段不参与重排 —— 演示中用 locked 标记简化。
"""
from datetime import date, datetime, timedelta
from typing import Dict, List, Tuple

from .model import (Order, Resource, Op, ScheduleEntry, business_days,
                    CHANGEOVER_MIN, SLOT_RATIO, minutes_to_time, BOTTLENECKS)

def _effective_capacity(resource: Resource) -> int:
    return int(resource.daily_minutes * (1 - SLOT_RATIO))

def schedule_bottlenecks(orders: List[Order], ops: Dict[str, List[Op]],
                         resources: Dict[str, Resource], week_start: date,
                         horizon_days: int = 5) -> Tuple[List[ScheduleEntry], Dict[str, List[dict]]]:
    """返回排程明细，以及每天的剩余能力（用于甘特图与解释）。"""
    days = business_days(week_start, horizon_days)
    cap = {code: _effective_capacity(r) for code, r in resources.items() if r.bottleneck}
    remaining = {code: {d: cap[code] for d in days} for code in cap}
    last_flute: Dict[Tuple[str, date], str] = {}
    entries: List[ScheduleEntry] = []
    day_usage: Dict[str, List[dict]] = {code: [] for code in cap}

    # 已确认订单优先，其次询单；组内按交期、优先级
    ordered = sorted(orders, key=lambda o: (0 if o.status == "confirmed" else 1, o.due, -o.priority))
    waline_day: Dict[str, date] = {}

    for o in ordered:
        earliest = days[0]
        for op in sorted(ops.get(o.id, []), key=lambda x: x.seq):
            if op.resource not in cap:
                continue
            code = op.resource
            start_day = max(earliest, days[0])
            placed = False
            while start_day <= days[-1]:
                slot = remaining[code][start_day]
                prev = last_flute.get((code, start_day))
                change = CHANGEOVER_MIN if (code == "W1" and prev and prev != o.flute) else 0
                need = op.minutes + change
                if need <= slot:
                    begin_min = cap[code] - slot + change
                    entries.append(ScheduleEntry(
                        order_id=o.id, resource=code,
                        start=minutes_to_time(start_day, begin_min),
                        end=minutes_to_time(start_day, begin_min + op.minutes)))
                    remaining[code][start_day] -= need
                    last_flute[(code, start_day)] = o.flute
                    day_usage[code].append({
                        "order_id": o.id, "day": start_day, "minutes": op.minutes,
                        "change": change, "start_min": begin_min,
                        "remaining": remaining[code][start_day], "status": o.status})
                    if code == "W1":
                        waline_day[o.id] = start_day
                    earliest = start_day  # 后道不早于前道当天
                    placed = True
                    break
                start_day += timedelta(days=1)
            if not placed:
                day_usage[code].append({
                    "order_id": o.id, "day": None, "minutes": op.minutes,
                    "change": 0, "start_min": None, "remaining": 0, "status": "unscheduled"})
    return entries, day_usage
