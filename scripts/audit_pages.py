# -*- coding: utf-8 -*-
"""逐页 UI 体检：不用肉眼看，量真浏览器里的渲染结果。

每页检查四件事：
1. 横向溢出：页面比视口宽（会出现横向滚动条）
2. 元素超出右边界：某个块伸出去了
3. 字号过小：正文小于 11px，投影/小屏看不清
4. 内容没加载：列表容器是空的（说明接口没通或渲染失败）

用法: python scripts/audit_pages.py --port 8866
"""

import argparse
import sys
import time

from playwright.sync_api import sync_playwright

PAGES = [
    ('overview', '交付总览', []),
    ('inquiry', '询单决策', []),
    ('decision', '交期决策引擎', []),
    ('orders', '订单跟踪', []),
    ('tasks', '任务中心', ['#taskBody', '#eventList']),
    ('closure', '执行闭环', ['#closureBody']),
    ('dispatch', 'Agent 调度', ['#dispTools', '#dispLog']),
    ('agents', 'Agent 协作', ['#agentList']),
    ('systems', '系统连接', ['#connBody', '#capList']),
    ('settings', '模型与飞书', []),
    ('audit', '调用审计', ['#auditBody', '#rsiBox']),
]

AUDIT_JS = r"""
() => {
  const out = {overflowX: 0, beyond: [], tiny: [], empty: [], docW: 0, viewW: 0};
  out.docW = document.documentElement.scrollWidth;
  out.viewW = document.documentElement.clientWidth;
  out.overflowX = Math.max(0, out.docW - out.viewW);

  const page = document.querySelector('.page.active');
  if (!page) return out;

  // 只看当前页里的元素
  const els = page.querySelectorAll('*');
  for (const el of els) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden') continue;

    if (r.right > out.viewW + 2) {
      out.beyond.push({tag: el.tagName, cls: el.className && el.className.toString().slice(0,40),
                       right: Math.round(r.right), txt: (el.textContent||'').trim().slice(0,30)});
    }
    const fs = parseFloat(st.fontSize);
    const hasText = el.children.length === 0 && (el.textContent||'').trim().length > 0;
    if (hasText && fs < 11) {
      out.tiny.push({fs: fs, txt: (el.textContent||'').trim().slice(0, 26)});
    }
  }
  // 去重后截断
  out.beyond = out.beyond.slice(0, 5);
  const seen = new Set();
  out.tiny = out.tiny.filter(t => { const k = t.fs + t.txt; if (seen.has(k)) return false; seen.add(k); return true; }).slice(0, 5);
  return out;
}
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8866)
    a = ap.parse_args()

    problems = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel='msedge', headless=True)
        pg = b.new_page(viewport={'width': 1920, 'height': 1080})
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)

        print(f"{'页面':<14}{'横向溢出':>10}{'超界元素':>10}{'小字':>6}{'空容器':>8}  备注")
        print('-' * 78)
        for pid, label, containers in PAGES:
            pg.goto(f'http://127.0.0.1:{a.port}/#{pid}', wait_until='networkidle', timeout=60000)
            time.sleep(2.2 if pid in ('dispatch', 'closure', 'tasks', 'agents') else 1.3)
            r = pg.evaluate(AUDIT_JS)

            empty = []
            for sel in containers:
                try:
                    txt = pg.locator(sel).first.inner_text(timeout=3000).strip()
                    if not txt or '加载中' in txt:
                        empty.append(sel)
                except Exception:
                    empty.append(sel + '(找不到)')

            note = ''
            if r['overflowX'] > 0:
                problems.append(f'{label}：页面横向溢出 {r["overflowX"]}px')
            for x in r['beyond']:
                problems.append(f'{label}：{x["tag"]}.{x["cls"]} 右边界 {x["right"]}px 超出视口「{x["txt"]}」')
            for t in r['tiny']:
                problems.append(f'{label}：字号 {t["fs"]}px 小于 11px「{t["txt"]}」')
            for e in empty:
                problems.append(f'{label}：容器 {e} 是空的（内容没加载出来）')
            if empty:
                note = '空: ' + ', '.join(empty)

            print(f'{label:<14}{r["overflowX"]:>10}{len(r["beyond"]):>10}{len(r["tiny"]):>6}{len(empty):>8}  {note}')

        if errs:
            print(f'\n页面报错 {len(errs)} 条:')
            for e in errs[:5]:
                print('  !', e[:150])
            problems.append(f'{len(errs)} 条页面报错')
        b.close()

    print('-' * 78)
    if problems:
        print(f'发现 {len(problems)} 个问题：')
        for p in problems:
            print('  [!!]', p)
        print('\nRESULT: FAIL')
        return 1
    print(f'{len(PAGES)} 页全部通过：无横向溢出、无超界、无小字、列表都有内容')
    print('\nRESULT: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
