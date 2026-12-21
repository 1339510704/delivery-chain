#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""诊断订单页：点「拉取 SAP」后到底渲染出了什么。"""

from __future__ import annotations

import sys
import time

from playwright.sync_api import sync_playwright

PORT = sys.argv[1] if len(sys.argv) > 1 else "8855"

with sync_playwright() as pw:
    b = pw.chromium.launch(channel="msedge", headless=True)
    page = b.new_page(viewport={"width": 1920, "height": 1080})
    logs = []
    page.on("console", lambda m: logs.append(f"{m.type}: {m.text}"))
    page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))

    page.goto(f"http://127.0.0.1:{PORT}/", wait_until="networkidle", timeout=60000)
    time.sleep(1.5)
    page.locator('.nav[data-page="orders"]').click()
    time.sleep(1)

    print("=== 点之前 #sapOrders ===")
    print(page.locator("#sapOrders").inner_text()[:300])

    # 找「拉取」按钮，用更精确的选择器
    btns = page.locator("#orders button")
    print(f"\n=== #orders 里的按钮 {btns.count()} 个 ===")
    for i in range(btns.count()):
        t = btns.nth(i).inner_text().strip()
        if t:
            print(f"  [{i}] {t[:40]!r}")

    print("\n=== 点「拉取 SAP 生产订单/计划订单」 ===")
    page.locator('#orders button:has-text("拉取 SAP")').first.click(timeout=20000)
    for wait in (3, 6, 10, 16, 24):
        time.sleep(wait - (0 if wait == 3 else 0))
        txt = page.locator("#sapOrders").inner_text()
        print(f"  {wait}s 后 #sapOrders 长度={len(txt)}  前80字={txt[:80]!r}")
        if "400000227273" in txt:
            print("  ✓ 已出现订单号")
            break

    print("\n=== 真排程按钮定位 ===")
    tb = page.locator('#sapOrders button:has-text("真排程")')
    print(f"  表格内「真排程」按钮数量: {tb.count()}")

    print("\n=== 控制台日志（前 10） ===")
    for l in logs[:10]:
        print("  ", l[:160])

    b.close()
