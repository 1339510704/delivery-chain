# -*- coding: utf-8 -*-
"""按页号 dump PPT 的形状（名称/坐标/段落数/文本），改之前先看清再动手。"""

import sys

from pptx import Presentation

SUB = r'E:\Desktop\Ai\04_参赛\华为创新智能体\提交材料\DEMO-交付链队-交付链'
PPT = SUB + r'\presentation\defense.pptx'

targets = [int(x) for x in sys.argv[1:]] or [10, 15, 18]

prs = Presentation(PPT)
for i, slide in enumerate(prs.slides, 1):
    if i not in targets:
        continue
    print(f'===== 第 {i} 页 =====')
    for sh in slide.shapes:
        if not sh.has_text_frame:
            continue
        tf = sh.text_frame
        txt = tf.text.strip()
        if not txt:
            continue
        paras = len(tf.paragraphs)
        sizes = []
        for p in tf.paragraphs:
            for r in p.runs:
                if r.font.size:
                    sizes.append(f'{r.font.size.pt:.0f}pt')
        print(f'  [{sh.shape_id}] {sh.name}  ({sh.left},{sh.top}) '
              f'{sh.width}x{sh.height}  段数={paras}  字号={sizes[:6]}')
        for p in tf.paragraphs:
            if p.text.strip():
                print(f'        | {p.text.strip()[:100]}')
