# -*- coding: utf-8 -*-
"""细排：只排瓶颈工序，按天找最早可插入时段。

规则：
- 交期优先（EDD），已确认订单先于询单；
- 同楞型相邻排，换楞加换型时间；
- 每天预留插单槽，不占满；
- 冻结区（前 2 天）的已确认段不参与重排 —— 演示中用 locked 标记简化。
- 一道工序当天排不完就跨天接着排（同一订单同一机台会有多段），
  否则大单会因为「没有哪一天单独装得下」被误判成排不进。
"""
from datetime import date, datetime, timedelta
from typing import Dict, List, Tuple

from .model import (Order, Resource, Op, ScheduleEntry, business_days,
                    CHANGEOVER_MIN, SLOT_RATIO, minutes_to_time, BOTTLENECKS)

def _effective_capacity(resource: Resource) -> int:
    return int(resource.daily_minutes * (1 - SLOT_RATIO))

def schedule_bottlenecks(orders: List[Order], ops: Dict[str, List[Op]],
                         resources: Dict[str, Resource], week_start: date,
                         horizon_days: int = 5,
                         split_ops: bool = False) -> Tuple[List[ScheduleEntry], Dict[str, List[dict]]]:
    """返回排程明细，以及每天的剩余能力（用于甘特图与解释）。

    split_ops=False（默认）：一道工序必须整段塞进某一天，塞不下就往后找，
    都塞不下判 unscheduled。交期承诺、甘特图都用这套，数字已经对外公布。
    split_ops=True：允许跨天接着排。插单代价必须用它——不然大单会因为
    「没有哪一天单独装得下」被判排不进，把「这单接不住」的结论算错。
    """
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
            need = float(op.minutes)
            # 先探一遍：这道工序在剩下的工作日里能不能整段排完？
            # 排不完就直接判 unscheduled，一点产能都不占——
            # 否则「排了一半」会被当成排进去了，完工日还是假的。
            probe, first_probe, avails = start_day, True, []
            while probe <= days[-1]:
                slot = remaining[code][probe]
                prev = last_flute.get((code, probe))
                change = CHANGEOVER_MIN if (first_probe and code == "W1" and prev and prev != o.flute) else 0
                avails.append(max(0.0, slot - change))
                first_probe = False
                probe += timedelta(days=1)
            # 能跨天就整周加起来看，不能跨天就只看单日最大的那一天
            room = sum(avails) if split_ops else (max(avails) if avails else 0.0)
            if room + 1e-9 < need:
                day_usage[code].append({
                    "order_id": o.id, "day": None, "minutes": op.minutes,
                    "change": 0, "start_min": None, "remaining": 0, "status": "unscheduled"})
                continue

            first_seg = True
            while need > 1e-9 and start_day <= days[-1]:
                slot = remaining[code][start_day]
                prev = last_flute.get((code, start_day))
                change = CHANGEOVER_MIN if (first_seg and code == "W1" and prev and prev != o.flute) else 0
                avail = slot - change
                if avail <= 0:
                    start_day += timedelta(days=1)
                    first_seg = True
                    continue
                take = min(need, avail)
                if not split_ops and need > avail:
                    start_day += timedelta(days=1)
                    first_seg = True
                    continue
                begin_min = cap[code] - slot + change
                entries.append(ScheduleEntry(
                    order_id=o.id, resource=code,
                    start=minutes_to_time(start_day, begin_min),
                    end=minutes_to_time(start_day, begin_min + take)))
                remaining[code][start_day] -= (take + change)
                last_flute[(code, start_day)] = o.flute
                day_usage[code].append({
                    "order_id": o.id, "day": start_day, "minutes": round(take, 1),
                    "change": change, "start_min": begin_min,
                    "remaining": remaining[code][start_day], "status": o.status})
                if code == "W1" and first_seg:
                    waline_day[o.id] = start_day
                earliest = start_day  # 后道不早于前道当天
                need -= take
                first_seg = False
                if need > 1e-9:
                    start_day += timedelta(days=1)
    return entries, day_usage
