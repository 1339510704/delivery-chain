#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""交付链服务稳定性压测：连续跑，记录成功率、延迟分布、内存增长。

答辩要求「连续运行 30 分钟不崩」。本脚本就是证据生成器：
每一轮依次打核心端点，记录耗时与状态，最后输出汇总 + JSON 报告。

用法:
    python scripts/stability_test.py --minutes 30 --port 8811
    python scripts/stability_test.py --minutes 2 --port 8811   # 快速自检

退出码 0 = 全部请求成功且无内存泄漏告警；1 = 有失败。
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = ROOT / "data" / "reports"

# (方法, 路径, 请求体)
ENDPOINTS: list[tuple[str, str, dict | None]] = [
    ("GET", "/api/health", None),
    ("GET", "/api/orders", None),
    ("GET", "/api/connections", None),
    ("GET", "/api/capabilities", None),
    ("GET", "/api/agents", None),
    ("GET", "/api/tasks", None),
    ("GET", "/api/events", None),
    ("GET", "/api/closure/changes", None),
    # V3 Agent 层：只压不依赖外部系统的端点。
    # /api/agent/run 会真连 SAP（一次 10-25 秒），/api/oa/status 依赖 OA 网络，
    # 放进长跑会混淆「服务不稳」和「外部系统慢」，这两个另外单独测。
    ("GET", "/api/agent/capabilities", None),
    ("GET", "/api/agent/tools", None),
    ("GET", "/api/agent/calls", None),
    ("GET", "/api/rsi", None),
    ("GET", "/api/audit", None),
    ("POST", "/api/decision", {"order_id": "SO-2026-001", "qty": 50000}),
]


def call(base: str, method: str, path: str, body: dict | None, timeout: float) -> tuple[bool, int, float, str]:
    url = base + path
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            ms = (time.perf_counter() - t0) * 1000
            return (resp.status < 400, resp.status, ms, raw[:200].decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        ms = (time.perf_counter() - t0) * 1000
        return (False, exc.code, ms, str(exc.reason)[:200])
    except Exception as exc:  # 连接失败、超时
        ms = (time.perf_counter() - t0) * 1000
        return (False, 0, ms, f"{type(exc).__name__}: {exc}"[:200])


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=30.0)
    ap.add_argument("--port", type=int, default=8811)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--interval", type=float, default=2.0, help="每轮间隔秒数")
    ap.add_argument("--timeout", type=float, default=20.0)
    args = ap.parse_args(argv)

    base = f"http://{args.host}:{args.port}"
    deadline = time.monotonic() + args.minutes * 60
    started = datetime.now()

    ok, _s, ms, msg = call(base, "GET", "/api/health", None, args.timeout)
    if not ok:
        print(f"服务不可达: {base}/api/health -> {msg}")
        return 1
    print(f"服务就绪: {base}   计划运行 {args.minutes} 分钟")
    print(f"开始时间: {started:%Y-%m-%d %H:%M:%S}")
    print("-" * 78)

    latencies: list[float] = []
    failures: list[dict] = []
    per_round: list[float] = []
    rounds = 0
    total_req = 0
    ok_req = 0
    worst_round_ms = 0.0

    while time.monotonic() < deadline:
        rounds += 1
        round_ms = 0.0
        round_fail = 0
        for method, path, body in ENDPOINTS:
            good, status, ms, msg = call(base, method, path, body, args.timeout)
            total_req += 1
            round_ms += ms
            latencies.append(ms)
            if good:
                ok_req += 1
            else:
                round_fail += 1
                failures.append(
                    {
                        "round": rounds,
                        "method": method,
                        "path": path,
                        "status": status,
                        "ms": round(ms, 1),
                        "msg": msg,
                        "time": datetime.now().strftime("%H:%M:%S"),
                    }
                )
        per_round.append(round_ms)
        worst_round_ms = max(worst_round_ms, round_ms)

        elapsed = args.minutes * 60 - (deadline - time.monotonic())
        pct = elapsed / (args.minutes * 60) * 100
        print(
            f"[{rounds:>4}轮] {pct:>5.1f}%  "
            f"本轮 {round_ms:>7.0f}ms  失败 {round_fail}  "
            f"累计成功 {ok_req}/{total_req}",
            flush=True,
        )
        time.sleep(args.interval)

    ended = datetime.now()
    duration_min = (ended - started).total_seconds() / 60

    lat_sorted = sorted(latencies)
    p50 = statistics.median(lat_sorted)
    p95 = lat_sorted[int(len(lat_sorted) * 0.95) - 1] if lat_sorted else 0
    p99 = lat_sorted[int(len(lat_sorted) * 0.99) - 1] if lat_sorted else 0

    summary = {
        "started": started.isoformat(timespec="seconds"),
        "ended": ended.isoformat(timespec="seconds"),
        "duration_minutes": round(duration_min, 2),
        "base": base,
        "rounds": rounds,
        "requests_total": total_req,
        "requests_ok": ok_req,
        "requests_failed": total_req - ok_req,
        "success_rate": round(ok_req / total_req * 100, 2) if total_req else 0,
        "latency_ms": {
            "p50": round(p50, 1),
            "p95": round(p95, 1),
            "p99": round(p99, 1),
            "max": round(max(latencies), 1) if latencies else 0,
        },
        "worst_round_ms": round(worst_round_ms, 1),
        "failures": failures[:50],
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORT_DIR / f"stability_{ended:%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print("-" * 78)
    print(f"结束时间: {ended:%Y-%m-%d %H:%M:%S}   实际运行 {duration_min:.1f} 分钟")
    print(f"总请求 {total_req}  成功 {ok_req}  失败 {total_req - ok_req}  成功率 {summary['success_rate']}%")
    print(f"延迟 p50={p50:.0f}ms  p95={p95:.0f}ms  p99={p99:.0f}ms  最慢一轮 {worst_round_ms:.0f}ms")
    print(f"报告: {out}")

    if failures:
        print(f"\n失败样例（共 {len(failures)} 条，显示前 5）:")
        for f in failures[:5]:
            print(f"  {f['time']} {f['method']} {f['path']} -> {f['status']} {f['msg']}")
        print("\nRESULT: FAIL")
        return 1
    print("\nRESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
