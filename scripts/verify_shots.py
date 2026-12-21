#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""核验截图是不是真的抓到了不同状态。

不看图（模型无视觉），用三条硬证据：
1. 逐张算像素哈希，两两比对，确认确实不同
2. 重新打开页面，检查关键文本是否真的出现在 DOM 里
3. 检查截图里非白像素占比，排除"抓到一张白屏"

用法: python scripts/verify_shots.py --port 8855 --dir demo/shots
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright
from PIL import Image

# 每张截图「应该出现」的关键文本（用来证明那一步真的发生了）
EXPECT: dict[str, list[str]] = {
    "01_overview": ["交付经营驾驶舱", "跟踪订单", "高风险订单"],
    "02_orders_initial": ["订单全程跟踪", "还没拉取"],
    "03_sap_loaded": ["SAP 300 测试机", "400000227273"],
    "04_schedule_result": ["三档交期", "把握度"],
    "05_audit_rsi": ["调用审计", "RSI 经验成长闭环"],
    "06_closure": ["业务执行闭环", "变更单"],
    "07_agents": ["Agent 协作中心", "openJiuwen"],
    "08_tasks": ["任务中心", "主动事件"],
    "09_systems": ["企业系统连接", "连接"],
}


def img_stats(p: Path) -> tuple[str, float, tuple[int, int]]:
    """返回 (内容哈希, 非白像素占比, 尺寸)。"""
    h = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    with Image.open(p) as im:
        rgb = im.convert("L")
        w, hgt = rgb.size
        px = rgb.load()
        total = 0
        ink = 0
        # 抽样统计，全图逐点太慢
        step = 7
        for y in range(0, hgt, step):
            for x in range(0, w, step):
                total += 1
                if px[x, y] < 245:
                    ink += 1
        return h, (ink / total if total else 0), (w, hgt)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8855)
    ap.add_argument("--dir", default="demo/shots")
    args = ap.parse_args(argv)

    d = Path(args.dir)
    files = sorted(d.glob("*.png"))
    if not files:
        print(f"{d} 里没有 png")
        return 2

    print("=== 1. 像素核验（哈希 / 非白占比 / 尺寸） ===")
    stats = {}
    seen: dict[str, str] = {}
    problems = []
    for f in files:
        h, ink, size = img_stats(f)
        stats[f.stem] = (h, ink, size)
        dup = seen.get(h)
        if dup:
            problems.append(f"{f.stem} 与 {dup} 像素完全相同 —— 说明那一步没生效")
        seen[h] = f.stem
        flag = ""
        if ink < 0.02:
            flag = "  ⚠️ 几乎全白，可能抓到空页"
            problems.append(f"{f.stem} 非白占比仅 {ink*100:.1f}%，疑似白屏")
        print(f"  {f.stem:<20} {h}  非白 {ink*100:5.1f}%  {size[0]}x{size[1]}{flag}")

    print("\n=== 2. DOM 核验（关键文本是否真的出现） ===")
    base = f"http://127.0.0.1:{args.port}/"

    def wait_for(selector: str, needle: str, timeout: float = 45) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                if needle in page.locator(selector).inner_text():
                    return True
            except Exception:
                pass
            time.sleep(1)
        return False

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(base, wait_until="networkidle", timeout=60000)
        time.sleep(1.5)

        # 按真实流程走一遍，每步都等到内容真出现再断言
        checks: list[tuple[str, str, str, str]] = [
            ("01_overview", "overview", "#overview", "交付经营驾驶舱"),
            ("02_orders_initial", "orders", "#sapOrders", "还没拉取"),
        ]
        for name, pid, sel, needle in checks:
            page.locator(f'.nav[data-page="{pid}"]').click(timeout=15000)
            time.sleep(1.2)
            got = wait_for(sel, needle, timeout=10)
            status = "OK" if got else f"缺 {needle!r}"
            if not got:
                problems.append(f"{name}: DOM 里找不到 {needle!r}")
            print(f"  {name:<20} {status}")

        # SAP 真表：必须等到订单号
        page.locator('#orders button:has-text("拉取 SAP")').first.click(timeout=20000)
        got = wait_for("#sapOrders", "400000227273", timeout=50)
        status = "OK（真 SAP 订单号已渲染）" if got else "缺订单号"
        if not got:
            problems.append("03_sap_loaded: 拉 SAP 后 DOM 里没有订单号 400000227273")
        print(f"  {'03_sap_loaded':<20} {status}")

        # 真排程：必须等到三档交期
        try:
            page.locator('#sapOrders button:has-text("真排程")').first.click(timeout=20000)
            got = wait_for("#sapScheduleResult", "三档交期", timeout=90)
            status = "OK（排程结果已出）" if got else "缺三档交期"
            if not got:
                problems.append("04_schedule_result: 真排程后 DOM 里没有三档交期")
            print(f"  {'04_schedule_result':<20} {status}")
        except Exception as exc:
            problems.append(f"04_schedule_result: 真排程点击失败 {str(exc)[:80]}")
            print(f"  {'04_schedule_result':<20} 点击失败")

        # 其余页面
        for name, pid in [("05_audit_rsi", "audit"), ("06_closure", "closure"),
                          ("07_agents", "agents"), ("08_tasks", "tasks"),
                          ("09_systems", "systems")]:
            page.locator(f'.nav[data-page="{pid}"]').click(timeout=15000)
            time.sleep(2.5 if pid in ("agents", "closure", "tasks") else 1.5)
            body = page.inner_text(f"#{pid}")
            missing = [k for k in EXPECT[name] if k not in body]
            status = "OK" if not missing else f"缺 {missing}"
            if missing:
                problems.append(f"{name}: DOM 里找不到 {missing}")
            print(f"  {name:<20} {status}")

        browser.close()

    print("\n=== 3. 结论 ===")
    if problems:
        for p in problems:
            print(f"  [!!] {p}")
        print("\nRESULT: FAIL")
        return 1
    print(f"  {len(files)} 张截图状态各不相同，无白屏")
    print("\nRESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
