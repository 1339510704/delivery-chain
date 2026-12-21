# -*- coding: utf-8 -*-
"""把 issue 草案整理成「可直接粘贴到 GitHub 提交框」的纯文本。

草案里有三样东西不能粘进去：
  - 顶部的「状态：草稿，未发布」说明
  - 末尾的「提交前检查」清单
  - 文件级的 H1（GitHub 标题框单独填）

这个脚本把它们剥掉，只留「标题」和「正文」，输出到 ecosystem/paste_ready/。

用法: python scripts/make_paste_ready.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'ecosystem' / 'paste_ready'

# (源文件, 输出文件名, 建议标签, 提交顺序)
DRAFTS = [
    ('docs/issue_草案1_agent_group静默跳过.md', '1_bug_agent_group_name.md',
     'bug, dev-experience', 1),
    ('ecosystem/issue_drafts.md', None, None, None),   # 索引文件，不处理
    ('docs/issue_草案2_制造业场景接入实测.md', '2_feedback_manufacturing.md',
     'experience-feedback', 2),
]

# 提交包里另外两份（英文）
SUB_DIR = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\提交材料\DEMO-交付链队-交付链\ecosystem')
EXTRA = [
    ('issue_draft_skillhub_validation.md', '3_feature_skillhub_cli.md',
     'enhancement, skillhub', 3),
    ('issue_draft_memory_probe.md', '4_docs_memory_immediate.md',
     'question, docs, agent-memory', 4),
]


def strip_header(text: str) -> str:
    """去掉顶部的 > 状态说明块和引用块。"""
    lines = text.splitlines()
    out = []
    started = False
    for ln in lines:
        if not started:
            if ln.startswith('>') or not ln.strip():
                continue
            started = True
        out.append(ln)
    return '\n'.join(out)


def cut_tail(text: str) -> str:
    """去掉「提交前检查」及之后的内容（含前面的 --- 分隔线）。"""
    m = re.search(r'\n---\s*\n\s*##\s*提交前检查', text)
    if m:
        return text[:m.start()]
    m = re.search(r'\n##\s*提交前检查', text)
    if m:
        return text[:m.start()]
    return text


def parse(text: str) -> tuple[str, str] | None:
    """拆成 (标题, 正文)。两种格式都支持：
    - 英文格式：`## Title` / `## Body`
    - 中文格式：`## 标题` 下面一行是标题，正文从下一个 `## ` 开始
    """
    t = cut_tail(strip_header(text))

    m = re.search(r'^##\s*Title\s*\n+(.+?)\n+##\s*Body\s*\n(.*)$', t, re.S | re.M)
    if m:
        return m.group(1).strip(), m.group(2).strip()

    m = re.search(r'^##\s*标题\s*\n+(.+?)\n(.*)$', t, re.S | re.M)
    if m:
        title = m.group(1).strip()
        body = m.group(2).strip()
        # 正文里第一个 `## xxx` 之前可能是空行，保留即可
        return title, body

    # 退路：第一个 H1 当标题
    m = re.search(r'^#\s+(.+?)\n(.*)$', t, re.S | re.M)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return None


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []

    jobs = [(ROOT / src, out, tags, order)
            for src, out, tags, order in DRAFTS if out]
    jobs += [(SUB_DIR / src, out, tags, order)
             for src, out, tags, order in EXTRA]

    for src, out_name, tags, order in jobs:
        if not src.is_file():
            print(f'  跳过（不存在）：{src}')
            continue
        parsed = parse(src.read_text(encoding='utf-8'))
        if not parsed:
            print(f'  解析失败：{src.name}')
            continue
        title, body = parsed
        # 标题里的 ** 在 GitHub 的 Title 框里会原样显示成星号，去掉
        title = re.sub(r'\*\*|__', '', title).strip()
        # 正文开头的 --- 会渲染成一条横线，去掉
        body = re.sub(r'^[-=]{3,}\s*\n+', '', body).strip()
        # 正文里如果还留着二级标题「## 现象」这类，保留——GitHub 里也是正文
        content = f'# {title}\n\n{body}\n'
        (OUT / out_name).write_text(content, encoding='utf-8')
        rows.append((order, out_name, title, tags, len(body)))
        print(f'  OK {out_name}  {len(body)} 字')

    # 索引
    idx = ['# 可直接粘贴的 issue 文本', '',
           '> 每份文件里就是「标题 + 正文」，整份复制进 GitHub 的 issue 提交框即可。',
           '> 顶部的 `# 标题` 那一行粘到「Title」框，其余粘到正文框。', '',
           '| 顺序 | 文件 | 标题 | 建议标签 |', '|---|---|---|---|']
    for order, name, title, tags, _ in sorted(rows):
        idx.append(f'| {order} | `{name}` | {title} | {tags} |')
    idx += ['',
            '## 提交顺序为什么是这样', '',
            '1 号（专家团 name 静默跳过）是**真 bug**，附了可直接 `git apply` 的补丁，先提它；',
            '2 号是制造业场景的实测反馈，正文里会引用 1 号，所以放第二个；',
            '3、4 号是独立的 feature / question，先后无所谓。', '',
            '## 提交前还要做三件事', '',
            '- [ ] 到仓库搜一遍有没有重复 issue（关键词：agent_group name / 静默跳过 / SkillHub CLI / memory add 即时检索）',
            '- [ ] 1 号提完后，把编号回填到 2 号的「关联 issue」处',
            '- [ ] PR 补丁等 1 号被维护方认可后再提，避免 issue/PR 同时开造成重复',
            '']
    (OUT / 'INDEX.md').write_text('\n'.join(idx), encoding='utf-8')
    print(f'\n索引：{OUT / "INDEX.md"}')
    print(f'共 {len(rows)} 份')
    return 0 if rows else 1


if __name__ == '__main__':
    sys.exit(main())
