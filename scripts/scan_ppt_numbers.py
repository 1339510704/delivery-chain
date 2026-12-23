# -*- coding: utf-8 -*-
"""扫 PPT 里所有数字类说法，跟当前真值对一遍。

当前真值（2026-12-24 实测）：
- ToolCard 工具 14 个：SAP 5 / OA 4 / 引擎 5
- 单元测试 150 个
- 演示视频 179 秒
- 视图 11 个
"""

from pathlib import Path

from pptx import Presentation

SUB = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\提交材料\DEMO-交付链队-交付链')
PPT = SUB / 'presentation' / 'defense.pptx'

WATCH = ['140', '81/81', '140/140', '12 个', '10 个', '引擎 3', '引擎 5',
         '14 个', '150', '117', '3 分钟', '179', '视图', '页']


def main() -> int:
    prs = Presentation(str(PPT))
    print(f'总页数: {len(prs.slides.__iter__.__self__._sldIdLst)}')
    print()
    for i, slide in enumerate(prs.slides, 1):
        texts = []
        for sh in slide.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip():
                texts.append(sh.text_frame.text.strip().replace('\n', ' / '))
        joined = ' ‖ '.join(texts)
        hit = [w for w in WATCH if w in joined]
        if hit:
            print(f'--- 第 {i} 页  命中 {hit}')
            for t in texts:
                if any(w in t for w in WATCH):
                    print(f'      {t[:110]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
