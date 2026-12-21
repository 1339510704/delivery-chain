# -*- coding: utf-8 -*-
"""测试总数从 79 统一改成 81（新增 2 条：无 SAP 时的本地演示路径）。

为什么要改：新增了 local_query_demo_orders / local_run_schedule，
并且 test_agent 里补了两条用例（没 SAP 时走本地、本地工具真出交期），
79 → 81。文档、PPT、README 里所有「79」都得跟着走。

要避开的数字：端口 8799、日期 2026-12-18、其他巧合含 79 的数。
所以只换带明确语境的写法。

用法: python scripts/bump_test_count.py [--dry]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUB = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\提交材料\DEMO-交付链队-交付链')

OLD, NEW = '79', '81'

# 只有这些语境里的 79 才是测试数
RULES = [
    (f'{OLD} 个用例', f'{NEW} 个用例'),
    (f'{OLD}/{OLD}', f'{NEW}/{NEW}'),
    (f'{OLD} 个自动化测试', f'{NEW} 个自动化测试'),
    (f'{OLD} 个测试', f'{NEW} 个测试'),
    (f'{OLD} 项测试', f'{NEW} 项测试'),
    (f'{OLD} 项', f'{NEW} 项'),
    (f'到 {OLD}。', f'到 {NEW}。'),
    (f'→ {OLD} 个用例全过', f'→ {NEW} 个用例全过'),
    (f'写「{OLD} 个', f'写「{NEW} 个'),
    # 构成也要对得上：新增的 2 条在 Agent 层，26 → 28
    # 14 + 8 + 12 + 28 + 19 = 81
    ('Agent 层 26', 'Agent 层 28'),
    ('Agent 层 26', 'Agent 层 28'),
]

TARGETS = [
    SUB / 'README.md',
    SUB / 'docs/官方赛题逐字审核记录.md',
    SUB / 'docs/文档更新记录_1221.md',
    SUB / 'docs/architecture.md',
    SUB / 'docs/deployment.md',
    SUB / 'docs/technical_solution.md',
    SUB / 'presentation/build_defense_v2.py',
    ROOT / 'docs/方案对照审计.md',
    ROOT / 'docs/长期任务与事件机制.md',
    ROOT / 'docs/DELIVERY_STATUS.md',
    ROOT / 'docs/KNOWN_GAPS.md',
    ROOT / 'docs/TEST_REPORT.md',
    ROOT / 'docs/V2_融合交付说明.md',
]

# 这些行是历史记录 / 端口号，不能动
SKIP_HINTS = ('2026-12-18', 'DELIVERY_PORT=8799', '8799')


def main() -> int:
    dry = '--dry' in sys.argv
    total = 0
    for f in TARGETS:
        if not f.is_file():
            print(f'  缺 {f.name}')
            continue
        lines = f.read_text(encoding='utf-8').splitlines(keepends=True)
        changed = 0
        for i, ln in enumerate(lines):
            if any(h in ln for h in SKIP_HINTS):
                continue
            new = ln
            for a, b in RULES:
                new = new.replace(a, b)
            # 兜底：孤立的 "79/79 测试" 之类已覆盖；再看纯数字后跟「测试」
            new = re.sub(rf'\b{OLD}\b(?=[^\d]{{0,4}}测试)', NEW, new)
            if new != ln:
                changed += 1
                total += 1
                if dry:
                    print(f'  {f.name} L{i+1}')
                    print(f'    - {ln.strip()[:100]}')
                    print(f'    + {new.strip()[:100]}')
                lines[i] = new
        if changed and not dry:
            f.write_text(''.join(lines), encoding='utf-8')
        if changed:
            print(f'{"[dry] " if dry else ""}{f.name}: {changed} 行')
    print(f'\n共 {total} 行')
    return 0


if __name__ == '__main__':
    sys.exit(main())
