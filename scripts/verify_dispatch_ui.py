# -*- coding: utf-8 -*-
"""验收 Agent 调度页：真浏览器点进去、真问一句、看工具链和答复有没有渲染。"""

import sys
import time

from playwright.sync_api import sync_playwright

PORT = sys.argv[1] if len(sys.argv) > 1 else '8866'


def main() -> int:
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel='msedge', headless=True)
        page = b.new_page(viewport={'width': 1920, 'height': 1080})
        errs = []
        page.on('pageerror', lambda e: errs.append(str(e)))
        page.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)

        page.goto(f'http://127.0.0.1:{PORT}/', wait_until='networkidle', timeout=90000)
        time.sleep(2)

        print('切到 Agent 调度页…')
        page.locator('.nav[data-page="dispatch"]').click(timeout=20000)
        time.sleep(4)

        hint = page.locator('#dispHint').inner_text()
        print('页脚提示:', hint[:120])
        tools = page.locator('#dispTools').inner_text()
        n_tools = tools.count('参数')
        print(f'工具卡渲染: {n_tools} 个（出现「参数」字样计数）')
        print('工具区前 160 字:', tools[:160].replace('\n', ' | '))

        print('\n点「测连通」跑一次真实调度…')
        page.locator('button:has-text("测连通")').click(timeout=20000)
        for _ in range(60):
            time.sleep(1)
            txt = page.locator('#dispResult').inner_text()
            if '调度链路' in txt:
                break
        result = page.locator('#dispResult').inner_text()
        print('结果区前 400 字:')
        for line in result.splitlines()[:14]:
            print('   ', line)

        log = page.locator('#dispLog').inner_text()
        print('\n调用日志行数:', max(0, log.count('\n')))

        ok = ('调度链路' in result and 'SAP' in result and 'OA' in result)
        page.screenshot(path='demo/shots/10_dispatch.png', full_page=False)
        print('\n截图: demo/shots/10_dispatch.png')

        if errs:
            print(f'\n页面报错 {len(errs)} 条:')
            for e in errs[:5]:
                print('  !', e[:160])
        b.close()

    if not ok:
        print('\nRESULT: FAIL —— 工具链或答复没渲染出来')
        return 1
    print('\nRESULT: PASS —— 页面真调了工具并渲染了链路')
    return 0


if __name__ == '__main__':
    sys.exit(main())
