# -*- coding: utf-8 -*-
"""验收地址栏路由：每个 #page 直达对应视图，刷新保持，无 JS 报错。"""

import sys
import time

from playwright.sync_api import sync_playwright

PORT = sys.argv[1] if len(sys.argv) > 1 else '8866'

ROUTES = [
    ('#overview', '交付总览'),
    ('#orders', '订单跟踪'),
    ('#tasks', '任务中心'),
    ('#closure', '执行闭环'),
    ('#dispatch', 'Agent 调度'),
    ('#agents', 'Agent 协作'),
    ('#systems', '系统连接'),
    ('#audit', '调用审计'),
]


def main() -> int:
    bad = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel='msedge', headless=True)
        pg = b.new_page(viewport={'width': 1920, 'height': 1080})
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))

        for route, expect in ROUTES:
            pg.goto(f'http://127.0.0.1:{PORT}/{route}', wait_until='networkidle', timeout=60000)
            time.sleep(1.6)
            title = pg.locator('#topTitle').inner_text().strip()
            active = pg.locator('.page.active').get_attribute('id') or ''
            # 标题里带导航图标（◈ ▤ ◎ ⇄ ⌘ …），所以用包含判断
            ok = (expect in title) and (active == route[1:])
            print(f'{route:<12} 标题={title:<16} 活动页={active:<12} {"OK" if ok else "FAIL"}')
            if not ok:
                bad.append(f'{route} 期望 {expect}/{route[1:]}，实际 {title}/{active}')

        # 刷新保持
        pg.goto(f'http://127.0.0.1:{PORT}/#dispatch', wait_until='networkidle')
        pg.reload(wait_until='networkidle')
        time.sleep(1.6)
        after = pg.locator('#topTitle').inner_text().strip()
        print(f'刷新后标题={after}')
        if 'Agent 调度' not in after:
            bad.append(f'刷新没保持，变成 {after}')

        if errs:
            print(f'页面报错 {len(errs)} 条:')
            for e in errs[:4]:
                print('  !', e[:150])
            bad.append(f'{len(errs)} 条 JS 报错')
        b.close()

    print('=' * 60)
    if bad:
        for x in bad:
            print('  [!!]', x)
        print('RESULT: FAIL')
        return 1
    print(f'{len(ROUTES)} 个路由全部直达，刷新保持，无 JS 报错')
    print('RESULT: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
