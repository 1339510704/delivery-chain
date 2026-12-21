# -*- coding: utf-8 -*-
"""抓「Agent 调度」页的真实截图，给演示视频用。

要点：必须等调度链路真渲染出来再截，不能按固定秒数睡
（SAP 取数一次要 8-16 秒，之前踩过这个坑）。
"""

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

PORT = sys.argv[1] if len(sys.argv) > 1 else '8866'
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path('demo/shots')

SHOTS = [
    # (文件名, 按钮文字, 判定已完成的标志文本, 超时秒, 跑之前要不要先填输入框)
    # 注意：点「查 OA 流程」会把输入框内容改掉，所以第二次跑交期必须显式重填，
    # 否则抓到的还是上一次的 OA 结果（踩过）。
    ('10_dispatch_oa', '查 OA 流程', '调度链路', 60, None),
    ('11_dispatch_date', '让 Agent 去调度', '调度链路', 90,
     '400000227273 这张单哪天能交'),
]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel='msedge', headless=True)
        page = b.new_page(viewport={'width': 1920, 'height': 1080})
        errs = []
        page.on('pageerror', lambda e: errs.append(str(e)))

        page.goto(f'http://127.0.0.1:{PORT}/', wait_until='networkidle', timeout=90000)
        time.sleep(2)
        page.locator('.nav[data-page="dispatch"]').click(timeout=20000)
        time.sleep(3)

        ok = 0
        for name, btn, marker, timeout, prefill in SHOTS:
            if prefill:
                page.fill('#dispQ', prefill)
                time.sleep(0.5)
            print(f'点「{btn}」…')
            try:
                page.locator(f'button:has-text("{btn}")').first.click(timeout=20000)
            except Exception as exc:
                print(f'  ! 点不到按钮: {str(exc)[:100]}')
                continue
            end = time.monotonic() + timeout
            got = False
            while time.monotonic() < end:
                time.sleep(1)
                try:
                    if marker in page.locator('#dispResult').inner_text():
                        got = True
                        break
                except Exception:
                    pass
            if not got:
                print(f'  ! {name} 等超时，链路没出来')
                continue
            time.sleep(2)
            page.screenshot(path=str(OUT / f'{name}.png'))
            kb = (OUT / f'{name}.png').stat().st_size / 1024
            txt = page.locator('#dispResult').inner_text()
            first = [l for l in txt.splitlines() if l.strip()][:4]
            print(f'  OK {name}.png  {kb:.0f}KB   首行: {first[1] if len(first) > 1 else first}')
            ok += 1

        b.close()
    if errs:
        print(f'页面报错 {len(errs)} 条:')
        for e in errs[:3]:
            print('  !', e[:150])
    print(f'\n完成 {ok}/{len(SHOTS)}')
    return 0 if ok == len(SHOTS) else 1


if __name__ == '__main__':
    sys.exit(main())
