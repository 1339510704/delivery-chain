# -*- coding: utf-8 -*-
"""把 PPT 里过期的数字和一句规则说明更新到 2026-12-24 的真值。

改两处：
1. 第 18 页 TextBox 10：138/138 → 150/150（测试数从 138 涨到 150）
2. 第 10 页 TextBox 18：补一句「命中范围按瓦楞层数判，7 张单只有 3 张命中」，
   把 2026-12-24 修的规则区分度讲出来

只改 run.text，不动段落结构和字号，避免冲掉格式。
"""

import shutil
from pathlib import Path

from pptx import Presentation

SUB = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\提交材料\DEMO-交付链队-交付链')
PPT = SUB / 'presentation' / 'defense.pptx'
BAK = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\chatgpt-最新demo不同版本材料1-2-3'
           r'\4\jiaofulian-final\_archive') / 'defense_before_1224.pptx'

EDITS = [
    (18, 'TextBox 10', '138/138', '150/150'),
    (10, 'TextBox 18',
     '同文本规则按去重只扣一次；回测环节未做。',
     '命中范围按瓦楞层数判，7 张单只有 3 张命中；同文本规则按去重只扣一次。'),
]


def main() -> int:
    BAK.parent.mkdir(parents=True, exist_ok=True)
    if not BAK.exists():
        shutil.copy2(PPT, BAK)
        print(f'已备份 → {BAK.name}')

    prs = Presentation(str(PPT))
    slides = list(prs.slides)
    for page, shape_name, old, new in EDITS:
        slide = slides[page - 1]
        hit = None
        for sh in slide.shapes:
            if sh.name == shape_name and sh.has_text_frame:
                hit = sh
                break
        if hit is None:
            print(f'  第{page}页找不到 {shape_name}')
            continue
        tf = hit.text_frame
        if len(tf.paragraphs) != 1:
            print(f'  第{page}页 {shape_name} 有 {len(tf.paragraphs)} 段，'
                  f'不是单段，跳过（避免冲格式）')
            continue
        p = tf.paragraphs[0]
        if len(p.runs) != 1:
            print(f'  第{page}页 {shape_name} 有 {len(p.runs)} 个 run，跳过')
            continue
        cur = p.runs[0].text
        if cur.strip() != old.strip():
            print(f'  第{page}页 {shape_name} 文本不是预期：{cur[:40]!r}')
            continue
        p.runs[0].text = new
        print(f'  第{page}页 {shape_name}: {old[:24]} → {new[:24]}')

    prs.save(str(PPT))
    print('已保存')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
