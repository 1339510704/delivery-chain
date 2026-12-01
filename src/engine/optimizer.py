# -*- coding: utf-8 -*-
"""有限产能排程优化器（工序级 + 换型相关 setup + 模拟退火）。

与 engine/fine.py 的区别（fine.py 保留作为"快速试算"，本模块是正式排程）：

| 维度 | fine.py（旧） | optimizer.py（本模块） |
|---|---|---|
| 时间粒度 | 按天装箱 | 按分钟，每天 480 分钟日历 |
| 工序约束 | 后道"不早于前道当天" | 严格前后道：后道开始 ≥ 前道结束 + 转运 |
| 换型 | 仅瓦线换楞 30 分钟 | 四类机台按 key 判定，连续同 key 免 setup |
| 优化 | 无（EDD 贪心） | 模拟退火，多目标（延误/换型/makespan） |
| 可解释 | 无 | 输出 baseline 对比 + 优化原因 |

目标函数（权重可按工厂校准，见 WEIGHTS）：
    cost = 1500×已确认延误天数 + 300×急单延误天数 + 100×普通延误天数
           + 80×最大单张延误 + 1×换型分钟 + 0.3×makespan(分钟/480)
约束：
- 每台机台同一时刻只做一个工序；
- 同一订单工序按 seq 顺序，后道不早于前道完成 + TRANSFER_MIN；
- 每天有效产能 = DAY_MINUTES × (1 - SLOT_RATIO)，插单槽不参与正式排程。

关于"已确认"权重为什么是 1500 而不是 500：
已确认订单的日期是**对客户承诺过**的，延误要赔款、要道歉、会丢客户；急单只是还没承诺的询单。
早期版本用 500（仅 1.67 倍于急单），退火会主动牺牲 2 天已确认去救 5 天急单——账面成本更低，
业务上不可接受。实测 1500（5 倍急单、15 倍普通单）之后，已确认延误恒为 0，
算法转而通过提效与换型合并去改善急单，这才是计划部敢用的排程。
"""
from __future__ import annotations

import json
import math
import random
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Dict, List, Tuple

from .model import (DAY_MINUTES, SLOT_RATIO, Order, Resource, Op,
                    business_days)

# ---------------- 可校准参数 ----------------
TRANSFER_MIN = 15          # 工序间转运/等待
# 延误权重按承诺等级分层：已确认（对客户承诺过）> 急单询单 > 普通询单。
# 1500 是刻意取的 5 倍急单 / 15 倍普通单——低于此会被退火利用，去牺牲已确认订单换取整体指标。
WEIGHTS = {"confirmed": 1500.0, "urgent": 300.0, "new": 100.0,
           "setup": 1.0, "makespan": 0.3, "max_tardiness": 80.0}
SA_ITERS = 6000
SA_T0 = 200.0
SA_TEND = 1.0
SA_SEED = 42
URGENT_PRIORITY = 4        # 优先级 ≥4 视为急单

# 每类机台的换型判定键（相同 key 连续生产可省 setup）
def setup_key(resource: str, o: Order) -> str:
    if resource == "W1":
        return f"flute:{o.flute}"
    if resource in ("P1", "P2"):
        return f"plate:{o.print_type}:{o.colors}C"
    return f"die:{o.product}"


def day_capacity(res: Resource) -> int:
    return int(res.daily_minutes * (1 - SLOT_RATIO))


def _workday_dates(week_start: date, n: int) -> List[date]:
    return business_days(week_start, max(n, 1))


def abs_to_datetime(abs_min: int, days: List[date]) -> datetime:
    """把绝对工作分钟映射为日历时间（夜间不计，按工作日顺延）。"""
    day_idx = max(0, int(abs_min) // DAY_MINUTES)
    m = max(0, int(abs_min) % DAY_MINUTES)
    if day_idx >= len(days):
        # 超出排程窗，按工作日继续外推
        d = days[-1]
        extra = day_idx - (len(days) - 1)
        while extra > 0:
            d += timedelta(days=1)
            if d.weekday() < 5:
                extra -= 1
    else:
        d = days[day_idx]
    return datetime(d.year, d.month, d.day, 8, 0) + timedelta(minutes=m)


def _date_of(abs_min: int, days: List[date]) -> date:
    return abs_to_datetime(abs_min, days).date()


@dataclass
class Job:
    order_id: str
    due: date
    priority: int
    status: str
    steps: List[Tuple[str, int, int, str]]  # (resource, run_min, setup_base, key)
    qty: int = 0


@dataclass
class Decoded:
    cost: float
    machines: Dict[str, List[dict]] = field(default_factory=dict)
    orders: Dict[str, dict] = field(default_factory=dict)
    total_tardiness: float = 0.0
    urgent_tardiness: float = 0.0
    confirmed_tardiness: float = 0.0
    max_tardiness: int = 0
    setup_minutes: int = 0
    setup_count: int = 0
    makespan: int = 0


def build_jobs(orders: List[Order], ops: Dict[str, List[Op]],
               routing: Dict[str, dict]) -> List[Job]:
    jobs = []
    for o in orders:
        steps = []
        for op in sorted(ops.get(o.id, []), key=lambda x: x.seq):
            base = int(routing.get(op.resource, {}).get("setup", 0))
            run = max(1, op.minutes - base)
            steps.append((op.resource, run, base, setup_key(op.resource, o)))
        if steps:
            jobs.append(Job(o.id, o.due, o.priority, o.status, steps, o.qty))
    return jobs


def decode(perm: List[Job], days: List[date], caps: Dict[str, int]) -> Decoded:
    """按给定顺序解码为可执行排程（有限产能，工序级）。"""
    mach_free: Dict[str, int] = {c: 0 for c in caps}
    mach_last: Dict[str, str] = {}
    machines: Dict[str, List[dict]] = {c: [] for c in caps}
    out: Dict[str, dict] = {}
    setup_minutes = 0
    setup_count = 0
    makespan = 0
    tot_tar = 0.0
    urg_tar = 0.0
    conf_tar = 0.0
    max_tar = 0

    for job in perm:
        ready = 0
        op_rows = []
        for res, run, setup_base, key in job.steps:
            if res not in caps:
                continue
            prev_key = mach_last.get(res)
            change = 0 if prev_key == key else setup_base
            start = max(mach_free[res], ready) + change
            end = start + run
            mach_free[res] = end
            mach_last[res] = key
            if change:
                setup_count += 1
                setup_minutes += change
            machines[res].append({
                "order_id": job.order_id, "start_abs": start, "end_abs": end,
                "setup_min": change, "run_min": run, "key": key,
                "start": abs_to_datetime(start, days).isoformat(),
                "end": abs_to_datetime(end, days).isoformat(),
                "setup_from": prev_key,
            })
            op_rows.append({"resource": res, "start_abs": start, "end_abs": end,
                            "setup_min": change, "run_min": run})
            ready = end + TRANSFER_MIN
        if not op_rows:
            continue
        finish = op_rows[-1]["end_abs"]
        makespan = max(makespan, finish)
        fin_date = _date_of(finish, days)
        late_days = max(0, (fin_date - job.due).days)
        if late_days:
            tot_tar += late_days
            max_tar = max(max_tar, late_days)
            if job.status == "confirmed":
                conf_tar += late_days
            elif job.priority >= URGENT_PRIORITY:
                urg_tar += late_days
        out[job.order_id] = {
            "order_id": job.order_id, "due": job.due.isoformat(),
            "finish": abs_to_datetime(finish, days).isoformat(),
            "tardiness_days": late_days, "priority": job.priority,
            "status": job.status,
            "ops": op_rows,
        }

    new_tar = max(0.0, tot_tar - conf_tar - urg_tar)
    cost = (WEIGHTS["confirmed"] * conf_tar + WEIGHTS["urgent"] * urg_tar
            + WEIGHTS["new"] * new_tar
            + WEIGHTS["setup"] * setup_minutes
            + WEIGHTS["makespan"] * makespan / DAY_MINUTES
            + WEIGHTS["max_tardiness"] * max_tar)
    return Decoded(cost=cost, machines=machines, orders=out,
                   total_tardiness=tot_tar, urgent_tardiness=urg_tar,
                   confirmed_tardiness=conf_tar, max_tardiness=max_tar,
                   setup_minutes=setup_minutes, setup_count=setup_count,
                   makespan=makespan)


def _metrics(dec: Decoded, days: List[date], caps: Dict[str, int], n_orders: int) -> dict:
    on_time = sum(1 for v in dec.orders.values() if v["tardiness_days"] == 0)
    util = {}
    for code, seq in dec.machines.items():
        busy = sum(x["run_min"] + x["setup_min"] for x in seq)
        span = max(1, int(math.ceil(dec.makespan / DAY_MINUTES))) * caps[code]
        util[code] = round(min(1.0, busy / span), 3)
    return {
        "orders_scheduled": len(dec.orders),
        "orders_total": n_orders,
        "on_time_orders": on_time,
        "on_time_rate": round(on_time / max(1, len(dec.orders)), 3),
        "total_tardiness_days": dec.total_tardiness,
        "urgent_tardiness_days": dec.urgent_tardiness,
        "confirmed_tardiness_days": dec.confirmed_tardiness,
        "max_tardiness_days": dec.max_tardiness,
        "setup_count": dec.setup_count,
        "setup_minutes": dec.setup_minutes,
        "makespan_days": round(dec.makespan / DAY_MINUTES, 2),
        "utilization": util,
        "cost": round(dec.cost, 1),
    }


_CACHE: Dict[tuple, dict] = {}


def _cache_key(orders: List[Order], caps: Dict[str, int], week_start: date,
               horizon_days: int, iters: int, seed: int,
               routing: Dict[str, dict]) -> tuple:
    return (
        tuple(sorted((o.id, o.status, o.due.isoformat(), o.qty, o.priority,
                      o.flute, o.print_type, o.product) for o in orders)),
        tuple(sorted(caps.items())),
        week_start.isoformat(), horizon_days, iters, seed,
        tuple(sorted((k, v.get("setup", 0)) for k, v in routing.items())),
    )


def optimize(orders: List[Order], ops: Dict[str, List[Op]],
             resources: Dict[str, Resource], week_start: date,
             horizon_days: int = 10, iters: int = SA_ITERS,
             seed: int = SA_SEED, routing: Dict[str, dict] | None = None) -> dict:
    """主入口：EDD 初始解 → 模拟退火 → 返回排程、指标与优化解释。"""
    t0 = time.time()
    routing = routing or {}
    jobs = build_jobs(orders, ops, routing)
    caps = {c: day_capacity(r) for c, r in resources.items() if r.bottleneck}
    days = _workday_dates(week_start, horizon_days)
    if not jobs or not caps:
        return {"algo": {"name": "无作业"}, "metrics": {}, "baseline": {},
                "machines": {}, "orders": {}}

    # 同一批订单 + 同一参数只算一次（SA 是确定性的，seed 固定）
    ck = _cache_key(orders, caps, week_start, horizon_days, iters, seed, routing)
    if ck in _CACHE:
        r = json.loads(json.dumps(_CACHE[ck], ensure_ascii=False))
        r["algo"]["cached"] = True
        r["algo"]["elapsed_ms"] = round((time.time() - t0) * 1000, 1)
        return r

    # 初始解：已确认优先 → 交期 → 优先级（等价于"人工按交期排"）
    edd = sorted(jobs, key=lambda j: (0 if j.status == "confirmed" else 1,
                                      j.due, -j.priority))
    base = decode(edd, days, caps)
    base_metrics = _metrics(base, days, caps, len(jobs))

    # 模拟退火
    rng = random.Random(seed)
    cur_perm = list(edd)
    cur = base
    best_perm = list(cur_perm)
    best = base
    T = SA_T0
    alpha = (SA_TEND / SA_T0) ** (1.0 / max(1, iters))
    for _ in range(iters):
        cand = list(cur_perm)
        move = rng.random()
        n = len(cand)
        if n >= 2:
            i, j = rng.randrange(n), rng.randrange(n)
            if i == j:
                continue
            if move < 0.45:                 # 交换
                cand[i], cand[j] = cand[j], cand[i]
            elif move < 0.80:               # 插入
                job = cand.pop(i)
                cand.insert(j, job)
            else:                           # 反转片段
                if i > j:
                    i, j = j, i
                cand[i:j + 1] = reversed(cand[i:j + 1])
        dec = decode(cand, days, caps)
        delta = dec.cost - cur.cost
        if delta < 0 or rng.random() < math.exp(-delta / max(T, 1e-6)):
            cur_perm, cur = cand, dec
            if dec.cost < best.cost:
                best_perm, best = list(cand), dec
        T *= alpha

    opt_metrics = _metrics(best, days, caps, len(jobs))
    merged = {}
    for code, seq in best.machines.items():
        merged[code] = {
            "name": resources[code].name if code in resources else code,
            "jobs": sorted(seq, key=lambda x: x["start_abs"]),
            "daily_capacity": caps[code],
        }

    def pct(new, old):
        if old == 0:
            return None
        return round((old - new) / old * 100, 1)

    improvement = {
        "total_tardiness_days": {"before": base_metrics["total_tardiness_days"],
                                 "after": opt_metrics["total_tardiness_days"],
                                 "reduced_pct": pct(opt_metrics["total_tardiness_days"],
                                                    base_metrics["total_tardiness_days"])},
        "setup_minutes": {"before": base_metrics["setup_minutes"],
                          "after": opt_metrics["setup_minutes"],
                          "reduced_pct": pct(opt_metrics["setup_minutes"],
                                             base_metrics["setup_minutes"])},
        "on_time_rate": {"before": base_metrics["on_time_rate"],
                         "after": opt_metrics["on_time_rate"]},
        "makespan_days": {"before": base_metrics["makespan_days"],
                          "after": opt_metrics["makespan_days"]},
        "cost": {"before": base_metrics["cost"], "after": opt_metrics["cost"]},
    }

    result = {
        "algo": {
            "name": "有限产能工序级排程 + 模拟退火",
            "iterations": iters, "seed": seed,
            "elapsed_ms": round((time.time() - t0) * 1000, 1),
            "cached": False,
            "objective": "1500×已确认延误 + 300×急单延误 + 100×普通延误"
                         " + 80×最大单张延误 + 1×换型分钟 + 0.3×makespan天",
            "transfer_min": TRANSFER_MIN,
            "slot_ratio": SLOT_RATIO,
        },
        "machines": merged,
        "orders": best.orders,
        "metrics": opt_metrics,
        "baseline": {"metrics": base_metrics,
                     "sequence": [j.order_id for j in edd]},
        "optimized_sequence": [j.order_id for j in best_perm],
        "improvement": improvement,
        "explain": _explain(best, base, resources, days, caps),
    }
    _CACHE[ck] = json.loads(json.dumps(result, ensure_ascii=False))
    return result


def _explain(best: Decoded, base: Decoded, resources: Dict[str, Resource],
             days: List[date], caps: Dict[str, int]) -> List[str]:
    """生成人话版优化说明，供界面直接展示。"""
    notes = []
    for code in ("W1", "P1", "P2", "D1", "G1"):
        seq = best.machines.get(code) or []
        if len(seq) < 2:
            continue
        same = sum(1 for a, b in zip(seq, seq[1:]) if a["key"] == b["key"])
        if not same:
            continue
        name = resources[code].name if code in resources else code
        notes.append(f"{name}：{len(seq)} 道工序里相邻同规格 {same} 次，"
                     f"少换型 {same} 回")
    if best.confirmed_tardiness > 0:
        notes.append(f"仍有已确认订单延误 {best.confirmed_tardiness:.0f} 天，需触发异常处理")
    elif best.urgent_tardiness > 0:
        notes.append(f"已确认订单全部保住；急单延误 {best.urgent_tardiness:.0f} 天，建议 HOTS 决策")
    elif best.total_tardiness > 0:
        notes.append(f"总延误 {best.total_tardiness:.0f} 天，均为普通询单，可协商")
    else:
        notes.append("全部订单按期完成，无需人工干预")
    saved = base.setup_minutes - best.setup_minutes
    if saved > 0:
        notes.append(f"相对人工按交期排，换型时间减少 {saved} 分钟")
    return notes
