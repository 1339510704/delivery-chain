# -*- coding: utf-8 -*-
"""用 CP-SAT 独立求解同一排程问题，给模拟退火的结果一个**可证明的界**。

## 这个模块回答什么问题

优化器（`optimizer.py`）用的是模拟退火——启发式，快，但没人能保证它给出的排程
离理论最优有多远。评委和计划部都会问一句："你这套排程到底好不好？"

光说"实测比 EDD 贪心好 37%"只能证明比另一个启发式好，证明不了接近最优。
这里换一条路：把同一个排程问题建成**约束规划模型**，交给 OR-Tools CP-SAT 独立求解，
拿到目标函数的下界（proven lower bound）。于是可以说：

    我们的解 ≤ 理论最优 × (1 + gap)

`gap` 是**启发式次优性的上界**，不是估计，是算出来的。

## 建的是同一个问题，还是更松的问题

模型与 `decode()` 保持同一套约束与目标：

- 每台机台同一时刻只做一个工序；
- 同一订单工序按 seq 顺序，后道不早于前道结束 + `TRANSFER_MIN`；
- 换型按 key 判定，连续同 key 免换型；每台机台**第一单也要付一次换型**
  （`decode()` 里 `mach_last` 初始为 None，None != key 必然计一次 setup）；
- 目标函数权重与 `WEIGHTS` 完全一致。

**唯一的差别**：`decode()` 只搜索"所有机台共用同一个订单顺序"（排列流水车间），
本模型允许每台机台独立排序。所以本模型的最优值 ≤ `decode()` 的最优值——
方向是对的：拿到的是**真下界**，据此算出的 gap 是次优性的上界，不会把结果吹好看。

## 精度

目标函数里 `0.3 × makespan / 480` 不是整数，统一放大 `SCALE = 480000` 倍
（`0.3/480 × 480000 = 300`，恰好整数）后按整数求解，避免浮点误差影响最优性判定。
排程窗之外的完工日按窗口末日计（低估延误）——同样只会让下界更低、gap 更大，
不会把结论做得比实际更好看。
"""
from __future__ import annotations

import time
from datetime import date
from typing import Dict, List, Optional

from .model import DAY_MINUTES
from .optimizer import (TRANSFER_MIN, URGENT_PRIORITY, WEIGHTS, Job)

# 0.3 × makespan(分钟) / 480 要变成整数：取 480000 作统一放大倍数
SCALE = 480000


def _setup_weight(key_a: str, key_b: str, setup_base: int) -> int:
    """与 decode() 一致：key 相同免换型，不同则付 setup_base。"""
    return 0 if key_a == key_b else setup_base


def _tardiness_table(due: date, days: List[date], max_day: int) -> List[int]:
    """day_idx -> 延误天数。窗口外的日子按窗口末日算（低估延误，下界更保守）。"""
    table = []
    for d in range(max_day + 1):
        idx = min(d, len(days) - 1)
        table.append(max(0, (days[idx] - due).days))
    return table


def solve_lower_bound(jobs: List[Job], days: List[date], caps: Dict[str, int],
                      time_limit: float = 30.0, workers: int = 8,
                      log: bool = False, mode: str = "perm") -> dict:
    """求解排程问题的目标函数下界。

    mode 决定解空间，两种都跑才说得清结论：

    - ``"perm"``（默认）：**与模拟退火完全同一个解空间**——所有机台共用同一个
      订单顺序（排列流水车间）。此时 CP-SAT 的最优值就是退火在搜的那个问题的最优解，
      两者的差是**退火本身的搜索损失**，这才是"我们的排程好不好"的诚实答案。
    - ``"relaxed"``：允许每台机台独立排序，问题变松，最优值只会更低。
      与 perm 的差 = **排列约束本身让掉了多少产能**。

    返回 dict：
        ok            是否成功建出模型并求解
        proven        是否已证明最优（status=OPTIMAL）
        objective     目前找到的最好目标值
        bound         已证明的下界（proven=True 时等于 objective）
        gap           启发式相对下界的最大次优比例（用 SA 成本喂进来后才有）
        solve_seconds 求解耗时
        status        CP-SAT 状态名
        horizon_min   建模用的时间上界
        nodes         机台节点数（诊断用）
        mode          解空间（perm / relaxed）
    """
    try:
        from ortools.sat.python import cp_model
    except Exception as exc:  # pragma: no cover - 环境缺 ortools 时的降级
        return {"ok": False, "reason": f"ortools 不可用：{exc}"}

    if not jobs:
        return {"ok": False, "reason": "没有可排的订单"}

    # ---- 时间上界：全部工时 + 最坏换型，宁大勿小 ----
    total_run = sum(run for j in jobs for (_r, run, _sb, _k) in j.steps)
    max_setup = max([sb for j in jobs for (_r, _run, sb, _k) in j.steps] + [0])
    horizon = total_run + max_setup * len(jobs) + TRANSFER_MIN * len(jobs) + DAY_MINUTES
    max_day = horizon // DAY_MINUTES + 2

    m = cp_model.CpModel()

    # ---- 每个 (job, step) 一个节点 ----
    starts: List[List[object]] = []
    ends: List[List[object]] = []
    node_key: List[List[str]] = []
    node_res: List[List[str]] = []
    for i, job in enumerate(jobs):
        s_row, e_row, k_row, r_row = [], [], [], []
        for k, (res, run, _sb, key) in enumerate(job.steps):
            if res not in caps:
                continue
            s = m.NewIntVar(0, horizon, f"s_{i}_{k}")
            e = m.NewIntVar(0, horizon, f"e_{i}_{k}")
            m.Add(e == s + run)
            s_row.append(s)
            e_row.append(e)
            k_row.append(key)
            r_row.append(res)
        if not s_row:
            return {"ok": False, "reason": f"订单 {job.order_id} 没有落在已知机台的工序"}
        starts.append(s_row)
        ends.append(e_row)
        node_key.append(k_row)
        node_res.append(r_row)

    # ---- 工序先后：同订单后道不早于前道 + 转运 ----
    for i in range(len(jobs)):
        for k in range(len(starts[i]) - 1):
            m.Add(starts[i][k + 1] >= ends[i][k] + TRANSFER_MIN)

    # ---- 排列约束：所有机台共用同一个订单顺序（与 decode 同一解空间）----
    ranks = None
    if mode == "perm":
        ranks = [m.NewIntVar(0, max(0, len(jobs) - 1), f"rank_{i}")
                 for i in range(len(jobs))]
        if len(jobs) > 1:
            m.AddAllDifferent(ranks)

    # ---- 机台互斥 + 换型：每台机台一条 circuit，弧上带 setup ----
    setup_terms = []
    per_machine_nodes: Dict[str, List[tuple]] = {}
    for i in range(len(jobs)):
        for k, res in enumerate(node_res[i]):
            per_machine_nodes.setdefault(res, []).append((i, k))

    node_count = 0
    for res, nodes in per_machine_nodes.items():
        node_count += len(nodes)
        n = len(nodes)
        # 节点 0..n-1 是工序，n 是回路虚节点
        arcs = []
        lit = {}
        for a in range(n + 1):
            for b in range(n + 1):
                if a == b:
                    continue
                if a == n and b == n:
                    continue
                v = m.NewBoolVar(f"arc_{res}_{a}_{b}")
                lit[(a, b)] = v
                arcs.append((a, b, v))
        m.AddCircuit(arcs)

        for a in range(n):
            ia, ka = nodes[a]
            for b in range(n):
                if a == b:
                    continue
                ib, kb = nodes[b]
                setup_min = _setup_weight(node_key[ia][ka], node_key[ib][kb],
                                          max(0, jobs[ib].steps[kb][2]))
                m.Add(starts[ib][kb] >= ends[ia][ka] + setup_min).OnlyEnforceIf(lit[(a, b)])
                # 排列语义：i 在 j 之前，则 i 的序号必须小于 j 的序号。
                # 同一订单在同一机台有两个工序时（ia == ib）这条不适用。
                if ranks is not None and ia != ib:
                    m.Add(ranks[ia] < ranks[ib]).OnlyEnforceIf(lit[(a, b)])
                if setup_min:
                    setup_terms.append((lit[(a, b)], setup_min))
            # 虚节点 -> 本机台第一单：也要付一次换型（与 decode 的 mach_last=None 一致）。
            # 注意 decode 里 start = max(mach_free, ready) + change，所以第一单是
            # **从第 setup 分钟开始**的，不只是记一笔成本——开工时间必须一起推后。
            ib, kb = nodes[a]
            first_setup = max(0, jobs[ib].steps[kb][2])
            if first_setup:
                setup_terms.append((lit[(n, a)], first_setup))
                m.Add(starts[ib][kb] >= first_setup).OnlyEnforceIf(lit[(n, a)])

    # ---- 延误与目标 ----
    tard_vars = []
    finish_vars = []
    tard_upper = 0
    for i, job in enumerate(jobs):
        fin = ends[i][-1]
        finish_vars.append(fin)
        day_idx = m.NewIntVar(0, max_day, f"day_{i}")
        m.AddDivisionEquality(day_idx, fin, DAY_MINUTES)
        tbl = _tardiness_table(job.due, days, max_day)
        upper = max(tbl) if tbl else 0
        tard_upper = max(tard_upper, upper)
        t = m.NewIntVar(0, upper, f"tard_{i}")
        m.AddElement(day_idx, [m.NewConstant(x) for x in tbl], t)
        tard_vars.append(t)

    makespan = m.NewIntVar(0, horizon, "makespan")
    m.AddMaxEquality(makespan, finish_vars)
    max_tard = m.NewIntVar(0, tard_upper, "max_tard")
    m.AddMaxEquality(max_tard, tard_vars)

    def job_weight(job: Job) -> int:
        if job.status == "confirmed":
            return int(WEIGHTS["confirmed"] * SCALE)
        if job.priority >= URGENT_PRIORITY:
            return int(WEIGHTS["urgent"] * SCALE)
        return int(WEIGHTS["new"] * SCALE)

    obj = []
    for i, job in enumerate(jobs):
        obj.append(job_weight(job) * tard_vars[i])
    obj.append(int(WEIGHTS["setup"] * SCALE) * sum(w * v for v, w in setup_terms))
    obj.append(int(round(WEIGHTS["makespan"] / DAY_MINUTES * SCALE)) * makespan)
    obj.append(int(WEIGHTS["max_tardiness"] * SCALE) * max_tard)
    m.Minimize(sum(obj))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit)
    solver.parameters.num_search_workers = int(workers)
    solver.parameters.log_search_progress = bool(log)
    t0 = time.time()
    status = solver.Solve(m)
    elapsed = time.time() - t0

    name = solver.StatusName(status)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {
            "ok": True,
            "proven": status == cp_model.OPTIMAL,
            "status": name,
            "objective": round(solver.ObjectiveValue() / SCALE, 3),
            "bound": round(solver.BestObjectiveBound() / SCALE, 3),
            "solve_seconds": round(elapsed, 2),
            "horizon_min": horizon,
            "nodes": node_count,
            "arcs": len(setup_terms),
            "mode": mode,
            "method": "cpsat_lower_bound",
        }
    return {"ok": False, "status": name, "reason": "CP-SAT 未找到可行解",
            "solve_seconds": round(elapsed, 2), "mode": mode}


def compare(sa_cost: float, lb: dict) -> Optional[dict]:
    """把模拟退火的成本与 CP-SAT 下界比一下，给出次优性上界。"""
    if not lb.get("ok"):
        return None
    bound = lb.get("bound")
    if not bound or bound <= 0:
        return None
    gap = (sa_cost - bound) / bound
    return {
        "sa_cost": round(sa_cost, 3),
        "lower_bound": round(bound, 3),
        "gap_upper": round(max(0.0, gap), 4),
        "gap_pct": f"{max(0.0, gap) * 100:.2f}%",
        "proven_optimal": bool(lb.get("proven")),
        "verdict": ("启发式解已在最优解上，差距 0"
                    if abs(sa_cost - bound) < 1e-6
                    else f"启发式解至多比理论最优差 {max(0.0, gap) * 100:.2f}%"),
    }
