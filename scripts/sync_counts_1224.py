# -*- coding: utf-8 -*-
"""把「12 个工具 / 140 个测试」这类过期数字统一扫成当前真值。

2026-12-24 现状（实测）：
- ToolCard 工具 14 个：SAP 5 / OA 4 / 引擎 5
- 单元测试 150 个（12-22 是 140，12-24 新增 test_rule_discrimination 10 条）

只改「当前状态」类表述；V2_融合交付说明、方案对照审计 这类过程记录里的
历史数字保留原样（那是当时的事实，改了反而变假话）。

用法：
    python scripts/sync_counts_1224.py          # 干跑，只列改动
    python scripts/sync_counts_1224.py --write  # 真写
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUB = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\提交材料\DEMO-交付链队-交付链')

# 只扫这些文件（当前状态类）
FILES = [
    ROOT / 'integrations' / 'mcp_server.py',
    ROOT / 'docs' / 'KNOWN_GAPS.md',
    ROOT / 'docs' / 'DELIVERY_STATUS.md',
    ROOT / 'docs' / 'TEST_REPORT.md',
    ROOT / 'docs' / '技术深度说明.md',
    ROOT / 'docs' / 'Agent调度与工具层.md',
    ROOT / 'README.md',
    SUB / 'docs' / 'KNOWN_GAPS.md',
    SUB / 'docs' / 'technical_solution.md',
    SUB / 'docs' / '技术深度说明.md',
    SUB / 'README.md',
]

# (旧写法, 新写法) —— 只换带明确语境的，不碰端口号/日期/其他巧合
RULES = [
    ('共 12 个：SAP 5 个', '共 14 个：SAP 5 个'),
    ('SAP 5 个 | OA 4 个 | 引擎 3 个', 'SAP 5 个 | OA 4 个 | 引擎 5 个'),
    ('引擎 3 个（拆解把握度/演示订单/演示排程）', '引擎 5 个（拆解把握度/演示订单/演示排程/插单三方案代价/负荷红线依据）'),
    ('**12 个 openJiuwen ToolCard 工具**（SAP 5 / OA 4 / 引擎 1）',
     '**14 个 openJiuwen ToolCard 工具**（SAP 5 / OA 4 / 引擎 5）'),
    ('12 个 openJiuwen ToolCard 工具', '14 个 openJiuwen ToolCard 工具'),
    ('统一封装成 10 个 openJiuwen ToolCard 工具', '统一封装成 14 个 openJiuwen ToolCard 工具'),
    ('140/140', '150/150'),
    ('140 个，含理论层', '150 个，含理论层'),
    ('81/81 通过（2026-12-21 实测：平台 6 + SAP 连接器 4 + RSI 4 + 任务引擎 8 + 业务执行闭环 12 + Agent 层 28 + OA 连接器 19）',
     '150/150 通过（2026-12-24 实测：平台 6 + SAP 连接器 4 + RSI 4 + 任务引擎 8 + 业务执行闭环 12 + Agent 层 28 + OA 连接器 19 + 理论层 20 + CP-SAT 5 + 图表 14 + 插单 10 + 规则区分度 10）'),
    ('**81/81 通过**（2026-12-21 实测：平台 6 + SAP 连接器 4 + RSI 4 + 任务引擎 8 + 业务执行闭环 12 + Agent 层 28 + OA 连接器 19）',
     '**150/150 通过**（2026-12-24 实测：平台 6 + SAP 连接器 4 + RSI 4 + 任务引擎 8 + 业务执行闭环 12 + Agent 层 28 + OA 连接器 19 + 理论层 20 + CP-SAT 5 + 图表 14 + 插单 10 + 规则区分度 10）'),
    ('**81/81 通过**（2026-12-21 实测：原 14 + 任务引擎 8 + 业务闭环 12 + Agent 层 28 + OA 连接器 19）',
     '**150/150 通过**（2026-12-24 实测：原 14 + 任务引擎 8 + 业务闭环 12 + Agent 层 28 + OA 连接器 19 + 理论层 20 + CP-SAT 5 + 图表 14 + 插单 10 + 规则区分度 10）'),
    ('81/81 通过（2026-12-21 实测：原 14 + 任务引擎 8 + 业务闭环 12 + Agent 层 28 + OA 连接器 19）',
     '150/150 通过（2026-12-24 实测：原 14 + 任务引擎 8 + 业务闭环 12 + Agent 层 28 + OA 连接器 19 + 理论层 20 + CP-SAT 5 + 图表 14 + 插单 10 + 规则区分度 10）'),
    ('单元测试：81/81 通过（2026-12-21 实测）', '单元测试：150/150 通过（2026-12-24 实测）'),
    ('最新状态日期：2026-12-21', '最新状态日期：2026-12-24'),
]


def main() -> int:
    write = '--write' in sys.argv
    total = 0
    for f in FILES:
        if not f.is_file():
            continue
        t = f.read_text(encoding='utf-8')
        orig = t
        hits = []
        for old, new in RULES:
            if old in t:
                n = t.count(old)
                t = t.replace(old, new)
                hits.append(f'    {n}× {old[:48]}')
        if t != orig:
            rel = str(f).replace(str(ROOT) + '\\', '').replace(str(SUB) + '\\', '[提交包]')
            print(f'  {rel}')
            for h in hits:
                print(h)
            total += 1
            if write:
                f.write_text(t, encoding='utf-8')
    print()
    print(f'{"已写入" if write else "待改"} {total} 个文件（干跑用 --write 真写）')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
