# -*- coding: utf-8 -*-
"""工具数从 10 统一改成 12（SAP 5 / OA 4 / 引擎 3）。

引擎从 1 变 3 是因为新加了 local_query_demo_orders / local_run_schedule，
让没有 SAP 权限的人也能演示。文档、PPT、README 里所有「10 个工具」都得跟着走，
否则评委数一遍发现对不上。

历史记录不改：docs/TEST_REPORT.md 里 2026-12-18 那段的 10/10 是当时的真实状态，
标注了「保留作过程记录」。

用法: python scripts/bump_tool_count.py [--dry]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUB = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\提交材料\DEMO-交付链队-交付链')

# 精确替换：只换这些写法，避免误伤「10 个用例」「10 条订单」之类
RULES = [
    ('10 个工具全部绑定成功', '12 个工具全部绑定成功'),
    ('10 个工具，每个都是 openJiuwen ToolCard', '12 个工具，每个都是 openJiuwen ToolCard'),
    ('### 7.3 10 个工具', '### 7.3 12 个工具'),
    ('## 三、10 个工具', '## 三、12 个工具'),
    ('10 个业务工具全部注册成', '12 个业务工具全部注册成'),
    ('10 个业务工具', '12 个业务工具'),
    ('承载 10 个业', '承载 12 个业'),
    ('10 个工具的目录', '12 个工具的目录'),
    ('这 10 个工具每个都是', '这 12 个工具每个都是'),
    ('里 10 个工具全部绑成 ToolCard', '里 12 个工具全部绑成 ToolCard'),
    ('`ready` 表示 10/10 已绑好', '`ready` 表示 12/12 已绑好'),
    ('sdk_bound=10/10', 'sdk_bound=12/12'),
    ('10 个工具（SAP 5 / OA 4 / 引擎 1）', '12 个工具（SAP 5 / OA 4 / 引擎 3）'),
    ('"10 个工具绑定 ToolCard，真调"', '"12 个工具绑定 ToolCard，真调"'),
    ('10 个工具绑定 openJiuwen ToolCard', '12 个工具绑定 openJiuwen ToolCard'),
    ('10 个工具逐个真调', '12 个工具逐个真调'),
    ('`bound=10/10`', '`bound=12/12`'),
    ('工具 10 个，全部绑定 openJiuwen ToolCard', '工具 12 个，全部绑定 openJiuwen ToolCard'),
    ('引擎 1：拆解把握度', '引擎 3：拆解把握度 / 演示订单 / 演示排程'),
    ('"OA 4：连通 / 转 ID / 查流程 / 审批草稿",\n                            "引擎 1', '"OA 4：连通 / 转 ID / 查流程 / 审批草稿",\n                            "引擎 3'),
]

# 这些文件的历史段落不动
SKIP_FILES = {'TEST_REPORT.md'}
SKIP_LINE_HINTS = ('2026-12-18', '保留作过程记录', '总计 10/10 通过', '10/10 通过**（原 6 项')

TARGETS = [
    SUB / 'README.md',
    SUB / 'docs/technical_solution.md',
    SUB / 'docs/deployment.md',
    SUB / 'docs/demo_walkthrough.md',
    SUB / 'ecosystem/ecosystem_report.md',
    SUB / 'presentation/build_defense_v2.py',
    ROOT / 'docs/technical_solution.md',
    ROOT / 'docs/Agent调度与工具层.md',
    ROOT / 'docs/OPENJIWEN_STATUS.md',
    ROOT / 'docs/TEST_REPORT.md',
    ROOT / 'docs/方案对照审计.md',
]


def main() -> int:
    dry = '--dry' in sys.argv
    total = 0
    for f in TARGETS:
        if not f.is_file():
            continue
        lines = f.read_text(encoding='utf-8').splitlines(keepends=True)
        changed = 0
        for i, ln in enumerate(lines):
            if f.name in SKIP_FILES and any(h in ln for h in SKIP_LINE_HINTS):
                continue
            new = ln
            for a, b in RULES:
                if a in new:
                    new = new.replace(a, b)
            if new != ln:
                changed += 1
                total += 1
                if dry:
                    tag = f.relative_to(f.parent.parent) if f.is_relative_to(f.parent.parent) else f.name
                    print(f'  {tag} L{i+1}')
                    print(f'    - {ln.strip()[:110]}')
                    print(f'    + {new.strip()[:110]}')
                lines[i] = new
        if changed and not dry:
            f.write_text(''.join(lines), encoding='utf-8')
        if changed:
            print(f'{"[dry] " if dry else ""}{f.name}: {changed} 行')
    print(f'\n共 {total} 行')
    return 0


if __name__ == '__main__':
    sys.exit(main())
