# -*- coding: utf-8 -*-
"""把提交包里最后 3 处过期数字改到当前真值（150 用例 / 14 个 ToolCard）。"""

from pathlib import Path

SUB = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\提交材料\DEMO-交付链队-交付链')

FIXES = [
    ('docs/deployment.md', '140 个用例', '150 个用例'),
    ('docs/technical_solution.md', '140 个用例', '150 个用例'),
    ('ecosystem/ecosystem_report.md', '共 12 个 ToolCard', '共 14 个 ToolCard'),
]

for rel, old, new in FIXES:
    f = SUB / rel
    if not f.is_file():
        print(f'  缺 {rel}')
        continue
    t = f.read_text(encoding='utf-8')
    n = t.count(old)
    if not n:
        print(f'  {rel} 没找到 {old!r}')
        continue
    f.write_text(t.replace(old, new), encoding='utf-8')
    print(f'  {rel}: {n} 处 {old} → {new}')
