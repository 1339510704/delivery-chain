#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""用本机 Edge 无头抓真实界面截图，给演示视频当素材。

不下载 chromium（用 channel='msedge'）。抓的是**真服务、真 SAP 数据**的界面。

关键点（踩过的坑）：
- SAP 拉数要 16 秒以上，必须等到订单号真出现，不能按固定秒数睡
- 「真排程」这段文字在页面说明里也有，必须限定在 #sapOrders 容器内找按钮

用法:
    python scripts/capture_ui.py --port 8855 --out demo/shots
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright


def shot(page, out: Path, name: str, label: str) -> bool:
    target = out / f"{name}.png"
    try:
        page.screenshot(path=str(target), full_page=False)
        kb = target.stat().st_size / 1024
        print(f"  OK   {name}.png  {kb:.0f}KB  ({label})")
        return True
    except Exception as exc:
        print(f"  FAIL {name}: {str(exc)[:120]}")
        return False


def wait_for_text(page, selector: str, needle: str, timeout: float = 40) -> bool:
    """等某个容器里出现指定文本，返回是否等到。"""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            if needle in page.locator(selector).inner_text():
                return True
        except Exception:
            pass
        time.sleep(1)
    return False


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8855)
    ap.add_argument("--out", default="demo/shots")
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    args = ap.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    base = f"http://127.0.0.1:{args.port}/"
    ok = 0

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True,
                                     args=["--force-device-scale-factor=1"])
        page = browser.new_page(viewport={"width": args.width, "height": args.height},
                                device_scale_factor=1)
        errs: list[str] = []
        page.on("pageerror", lambda e: errs.append(str(e)))

        page.goto(base, wait_until="networkidle", timeout=60000)
        time.sleep(1.5)

        def goto(page_id: str) -> None:
            page.locator(f'.nav[data-page="{page_id}"]').click(timeout=15000)
            time.sleep(1.2)

        # 1 首页
        goto("overview")
        ok += shot(page, out, "01_overview", "overview")

        # 2 订单页（还没拉数）
        goto("orders")
        ok += shot(page, out, "02_orders_initial", "orders 初始")

        # 3 拉 SAP 真数据 —— 等到订单号真出现
        page.locator('#orders button:has-text("拉取 SAP")').first.click(timeout=20000)
        got = wait_for_text(page, "#sapOrders", "400000227273", timeout=45)
        print(f"  .. SAP 数据{'已加载' if got else '超时未加载'}")
        ok += shot(page, out, "03_sap_loaded", "SAP 真表")

        # 4 真排程 —— 点表格里那个按钮，等结果区出「三档交期」
        try:
            page.locator('#sapOrders button:has-text("真排程")').first.click(timeout=20000)
            got2 = wait_for_text(page, "#sapScheduleResult", "三档交期", timeout=90)
            print(f"  .. 排程结果{'已出' if got2 else '超时未出'}")
            time.sleep(1.5)
            page.locator("#sapScheduleResult").scroll_into_view_if_needed()
            time.sleep(0.6)
        except Exception as exc:
            print(f"  !! 真排程点击失败: {str(exc)[:120]}")
        ok += shot(page, out, "04_schedule_result", "三档交期")

        # 5-9 其余页面
        for name, pid, label in [
            ("05_audit_rsi", "audit", "调用审计 + RSI"),
            ("06_closure", "closure", "执行闭环"),
            ("07_agents", "agents", "Agent 协作 + openJiuwen"),
            ("08_tasks", "tasks", "任务中心"),
            ("09_systems", "systems", "系统连接"),
        ]:
            goto(pid)
            time.sleep(2.0 if pid in ("agents", "closure", "tasks") else 1.0)
            ok += shot(page, out, name, label)

        browser.close()

    if errs:
        print(f"\n页面报错 {len(errs)} 条（前 3）:")
        for e in errs[:3]:
            print("  !", e[:180])

    print(f"\n完成 {ok}/9 张 -> {out}")
    return 0 if ok == 9 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
