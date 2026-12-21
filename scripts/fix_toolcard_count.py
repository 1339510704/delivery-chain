# -*- coding: utf-8 -*-
"""把剩下三处「10 个 ToolCard」类写法统一成 12。

README 和 ecosystem_report 是现状描述，直接改数字。
文档更新记录是历史动作描述（当时从 3 个改到 10 个），保留 10 但加注现在是多少。
"""

from pathlib import Path

SUB = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\提交材料\DEMO-交付链队-交付链')

FIX = [
    # (文件, 原文, 新文)
    (SUB / 'README.md',
     'Agent 调度层：10 个 openJiuwen ToolCard',
     'Agent 调度层：12 个 openJiuwen ToolCard'),
    (SUB / 'ecosystem/ecosystem_report.md',
     'Agent 调度层共 10 个 ToolCard',
     'Agent 调度层共 12 个 ToolCard'),
    (SUB / 'docs/文档更新记录_1221.md',
     'agent-core 从「3 个工具」改「10 个 ToolCard」',
     'agent-core 从「3 个工具」改「12 个 ToolCard」（当时是 10 个，后补 2 个本地演示工具）'),
]


def main() -> int:
    ok = 0
    for f, old, new in FIX:
        if not f.is_file():
            print(f'  缺 {f.name}')
            continue
        t = f.read_text(encoding='utf-8')
        if old not in t:
            print(f'  未匹配 {f.name}')
            continue
        f.write_text(t.replace(old, new), encoding='utf-8')
        print(f'  改 {f.name}')
        ok += 1
    print(f'\n共 {ok} 处')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
