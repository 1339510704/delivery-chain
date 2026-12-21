# -*- coding: utf-8 -*-
"""排程红线的理论依据：排队论。

问题
----
「周负荷超过 85% 的周不排」这条线，原来的依据是经验。评委问一句
「凭什么是 85%，不是 80% 或 90%」，答不上来。

这里用 **Kingman 公式**（也叫 VUT 方程）把它算出来：

    E[W] ≈ (ρ / (1 - ρ)) · ((Ca² + Cs²) / 2) · E[S]

    ρ     利用率（周负荷率）
    Ca²   到达过程变异系数平方（订单来的乱不乱）
    Cs²   加工时间变异系数平方（机台稳不稳）
    E[S]  平均加工时间

注意 ρ/(1-ρ) 这一项：ρ 越接近 1，等待时间爆炸式增长。

    ρ = 0.80 → 4.0 倍
    ρ = 0.85 → 5.7 倍
    ρ = 0.90 → 9.0 倍
    ρ = 0.95 → 19.0 倍

从 0.85 提到 0.90，只多放 5 个百分点产能，等待时间从 5.7 倍涨到 9 倍。
这就是「不能排满」的数学原因，不是拍脑袋。

另外两条也在这里：
- **Little 定律** L = λW：在制品数量 = 到达率 × 停留时间，用来校验产能数据自洽。
- **插单槽的必要性**：预留 8% 相当于把有效 ρ 压到 0.92 以下，
  给急单留出不会让等待时间失控的余量。
"""
from math import isclose
from typing import Dict, List, Optional

# 当前系统参数，与 model.py 保持一致
LOAD_RED_LINE = 0.85
SLOT_RATIO = 0.08
DAY_MINUTES = 480


def kingman_wait(utilization: float,
                 cv_arrival: float = 1.0,
                 cv_service: float = 0.3,
                 mean_service_min: float = 120.0) -> Optional[float]:
    """Kingman 公式：给定利用率，估算平均排队等待时间（分钟）。

    利用率 >= 1 时系统不稳定，等待时间发散，返回 None。
    """
    rho = float(utilization)
    if rho >= 1.0:
        return None
    if rho <= 0.0:
        return 0.0
    inflation = rho / (1.0 - rho)
    variability = (cv_arrival ** 2 + cv_service ** 2) / 2.0
    return inflation * variability * float(mean_service_min)


def wait_inflation(utilization: float) -> Optional[float]:
    """只取 ρ/(1-ρ) 这一项：等待时间相对加工时间被放大了几倍。"""
    rho = float(utilization)
    if rho >= 1.0:
        return None
    if rho <= 0.0:
        return 0.0
    return rho / (1.0 - rho)


def red_line_table(mean_service_min: float = 120.0,
                   cv_arrival: float = 1.0,
                   cv_service: float = 0.3) -> List[dict]:
    """扫一遍常见利用率，给出等待时间，用来画图或写进文档。"""
    rows = []
    for rho in (0.50, 0.60, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 0.99):
        inf = wait_inflation(rho)
        w = kingman_wait(rho, cv_arrival, cv_service, mean_service_min)
        rows.append({
            "utilization": rho,
            "inflation": round(inf, 2) if inf is not None else None,
            "wait_min": round(w, 1) if w is not None else None,
            "is_red_line": isclose(rho, LOAD_RED_LINE, abs_tol=1e-9),
        })
    return rows


def utilization_for_wait_budget(wait_budget_min: float,
                                mean_service_min: float = 120.0,
                                cv_arrival: float = 1.0,
                                cv_service: float = 0.3) -> Optional[float]:
    """反过来算：要让平均等待不超过预算，利用率最高能到多少。

    ρ/(1-ρ) · V · E[S] <= budget  =>  ρ <= x/(1+x)，x = budget/(V·E[S])
    """
    variability = (cv_arrival ** 2 + cv_service ** 2) / 2.0
    denom = variability * float(mean_service_min)
    if denom <= 0 or wait_budget_min <= 0:
        return None
    x = float(wait_budget_min) / denom
    return x / (1.0 + x)


def justify_red_line(cv_arrival: float = 1.0,
                     cv_service: float = 0.3,
                     mean_service_min: float = 120.0) -> dict:
    """把「为什么是 85%」算成一段可直接写进材料的话。"""
    at_line = wait_inflation(LOAD_RED_LINE)
    at_90 = wait_inflation(0.90)
    at_95 = wait_inflation(0.95)
    budget = kingman_wait(LOAD_RED_LINE, cv_arrival, cv_service, mean_service_min)
    # 预留插单槽后的有效利用率
    effective = LOAD_RED_LINE * (1.0 - SLOT_RATIO)
    return {
        "red_line": LOAD_RED_LINE,
        "slot_ratio": SLOT_RATIO,
        "effective_utilization_with_slot": round(effective, 4),
        "inflation_at_line": round(at_line, 2),
        "inflation_at_90": round(at_90, 2),
        "inflation_at_95": round(at_95, 2),
        "wait_at_line_min": round(budget, 1) if budget is not None else None,
        "formula": "E[W] ≈ (ρ/(1-ρ))·((Ca²+Cs²)/2)·E[S]",
        "source": "Kingman 1961 / VUT 方程，排队论标准近似",
        "statement": (
            f"负荷 {LOAD_RED_LINE:.0%} 时，等待时间被放大 {at_line:.1f} 倍；"
            f"到 90% 是 {at_90:.1f} 倍，95% 是 {at_95:.1f} 倍。"
            f"红线定在 {LOAD_RED_LINE:.0%}，是为了把等待膨胀控制在 {at_line:.1f} 倍以内，"
            f"再预留 {SLOT_RATIO:.0%} 插单槽，有效利用率压到 {effective:.0%} 以下。"
        ),
    }


def littles_law(wip: float, throughput_per_day: float) -> Optional[float]:
    """Little 定律：停留时间 = 在制品 / 日产出。用于校验产能数据自洽。"""
    if throughput_per_day <= 0:
        return None
    return float(wip) / float(throughput_per_day)


def check_littles_law(wip: float, throughput_per_day: float,
                      observed_cycle_days: float,
                      tolerance: float = 0.25) -> dict:
    """实测周转天数与 Little 定律预测值对比，偏差超过 tolerance 就报警。"""
    predicted = littles_law(wip, throughput_per_day)
    if predicted is None:
        return {"ok": False, "reason": "日产出为 0，无法校验"}
    dev = (observed_cycle_days - predicted) / predicted if predicted else None
    return {
        "ok": dev is not None and abs(dev) <= tolerance,
        "predicted_days": round(predicted, 2),
        "observed_days": observed_cycle_days,
        "deviation": round(dev, 4) if dev is not None else None,
        "tolerance": tolerance,
        "formula": "L = λ·W  =>  W = L/λ",
    }
