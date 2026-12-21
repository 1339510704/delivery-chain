#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""答辩 PPT 版式体检：算每页的留白率、文字密度、元素分布。

不靠肉眼，纯几何统计。检查项：
- 留白率：内容包围盒占页面比例。过低=挤，过高=空
- 单页文字量：超过阈值说明该页讲不完，要拆
- 元素重叠：任意两个形状的包围盒相交面积占比
- 字号阶梯：全篇字号种类是否过多（视觉混乱）
- 越界：形状是否超出页面安全区

用法:
    python verify_layout.py <pptx路径>
退出码 0 = 无严重问题。
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from pptx import Presentation
from pptx.util import Emu

# 判定阈值
DENSITY_LOW = 0.06   # 内容包围盒小于页面 6% → 太空
DENSITY_HIGH = 0.92  # 超过 92% → 贴边太满
CHARS_HEAVY = 320    # 单页正文字数上限
CHARS_HEAVY_CN = 260  # 中文按更严格算
OVERLAP_RATIO = 0.30  # 两形状重叠面积占较小者比例
FONT_SIZES_MAX = 9    # 字号种类上限


def shape_box(sh):
    if sh.left is None or sh.top is None or sh.width is None or sh.height is None:
        return None
    return (sh.left, sh.top, sh.width, sh.height)


def overlap_area(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ox = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    oy = max(0, min(ay + ah, by + bh) - max(ay, by))
    return ox * oy


def main(argv):
    if len(argv) < 2:
        print("用法: python verify_layout.py <pptx>")
        return 2
    path = Path(argv[1])
    if not path.is_file():
        print(f"文件不存在: {path}")
        return 2

    prs = Presentation(str(path))
    pw, ph = prs.slide_width, prs.slide_height
    page_area = pw * ph
    issues = []
    print(f"文件: {path.name}")
    print(f"页数: {len(prs.slides)}   页面: {Emu(pw).inches:.3f}x{Emu(ph).inches:.3f} in")
    print("-" * 72)
    print(f"{'页':>3}  {'留白':>6}  {'字数':>5}  {'形状':>4}  {'最小字':>5}  {'越界':>4}  备注")
    print("-" * 72)

    all_sizes = Counter()

    for idx, slide in enumerate(prs.slides, 1):
        boxes = []
        chars = 0
        sizes = []
        out_of_bounds = 0

        for sh in slide.shapes:
            box = shape_box(sh)
            if box:
                boxes.append((sh, box))
                if box[0] < 0 or box[1] < 0 or box[0] + box[2] > pw or box[1] + box[3] > ph:
                    out_of_bounds += 1
            if sh.has_text_frame:
                for para in sh.text_frame.paragraphs:
                    for run in para.runs:
                        t = run.text or ""
                        chars += len(t.strip())
                        if run.font.size:
                            pt = run.font.size.pt
                            sizes.append(pt)
                            all_sizes[pt] += 1

        # 内容包围盒
        if boxes:
            minx = min(b[1][0] for b in boxes)
            miny = min(b[1][1] for b in boxes)
            maxx = max(b[1][0] + b[1][2] for b in boxes)
            maxy = max(b[1][1] + b[1][3] for b in boxes)
            density = ((maxx - minx) * (maxy - miny)) / page_area
        else:
            density = 0.0

        min_size = min(sizes) if sizes else 0
        notes = []
        if density < DENSITY_LOW:
            notes.append("过空")
            issues.append(f"第{idx}页: 内容只占 {density*100:.1f}%，太空")
        if density > DENSITY_HIGH:
            notes.append("过满")
            issues.append(f"第{idx}页: 内容占 {density*100:.1f}%，贴边太满")
        if chars > CHARS_HEAVY_CN:
            notes.append("字多")
            issues.append(f"第{idx}页: {chars} 字，单页讲不完，建议拆")
        if out_of_bounds:
            notes.append(f"越界{out_of_bounds}")
            issues.append(f"第{idx}页: {out_of_bounds} 个形状超出页面")
        if min_size and min_size < 10:
            notes.append(f"字小{min_size:.0f}pt")
            issues.append(f"第{idx}页: 最小字号 {min_size:.0f}pt，投影看不清")

        # 重叠检查（只看文本框之间，忽略背景）
        tb = [(sh, b) for sh, b in boxes if sh.has_text_frame and (sh.text_frame.text or "").strip()]
        for i in range(len(tb)):
            for j in range(i + 1, len(tb)):
                a, b = tb[i][1], tb[j][1]
                ov = overlap_area(a, b)
                smaller = min(a[2] * a[3], b[2] * b[3])
                if smaller > 0 and ov / smaller > OVERLAP_RATIO:
                    notes.append("压字")
                    issues.append(
                        f"第{idx}页: 「{tb[i][0].text_frame.text[:12]}」与「{tb[j][0].text_frame.text[:12]}」重叠 {ov/smaller*100:.0f}%"
                    )
                    break
            else:
                continue
            break

        print(
            f"{idx:>3}  {density*100:>5.1f}%  {chars:>5}  {len(boxes):>4}  "
            f"{min_size:>5.0f}  {out_of_bounds:>4}  {' '.join(notes)}"
        )

    print("-" * 72)
    print(f"全篇字号种类: {len(all_sizes)}  分布: {dict(sorted(all_sizes.items(), reverse=True))}")
    if len(all_sizes) > FONT_SIZES_MAX:
        issues.append(f"字号种类 {len(all_sizes)} 种，超过 {FONT_SIZES_MAX}，视觉会乱")

    if issues:
        print(f"\n发现 {len(issues)} 个问题:")
        for i in issues:
            print(f"  [!!] {i}")
        print("\nRESULT: FAIL")
        return 1
    print("\nRESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
