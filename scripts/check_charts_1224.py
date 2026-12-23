# -*- coding: utf-8 -*-
"""不看图也能验图：查 PNG 尺寸/留白、SVG 里的元素有没有画出画布。

当前模型读不了图片，所以改成数值校验：
1. PNG 实际像素尺寸、非白像素占比（太低说明图是空的）
2. SVG 画布 viewBox 与所有元素坐标范围（超出就是画飞了）
3. SVG 里文字条数与最长一条（太挤说明排版有问题）
"""

import re
import sys
import urllib.request
from pathlib import Path

from PIL import Image

BASE = 'http://127.0.0.1:8765/api/chart'
CHARTS = [
    ('rccp', 'rccp?format=png&scale=2', 'rccp?format=svg'),
    ('gantt', 'gantt?format=png&scale=2&iters=200', 'gantt?format=svg&iters=200'),
    ('insert', 'insert?format=png&scale=2&qty=80000&due=2026-11-19',
     'insert?format=svg&qty=80000&due=2026-11-19'),
]
OUT = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\delivery-chain\logs\charts_1224')


def fetch(url):
    with urllib.request.urlopen(BASE + '/' + url, timeout=120) as r:
        return r.read()


def check_png(name, data):
    p = OUT / (name + '.png')
    p.write_bytes(data)
    im = Image.open(p).convert('RGB')
    w, h = im.size
    px = im.load()
    nonwhite = 0
    step = max(1, w // 200)
    total = 0
    for y in range(0, h, step):
        for x in range(0, w, step):
            r, g, b = px[x, y]
            total += 1
            if r < 245 or g < 245 or b < 245:
                nonwhite += 1
    ratio = nonwhite / max(1, total)
    print(f'  PNG {w}x{h}  非白像素 {ratio:.1%}  '
          f'{"太空白" if ratio < 0.02 else "有内容"}')


def check_svg(name, data):
    s = data.decode('utf-8', 'replace')
    vb = re.search(r'viewBox="([\d.\- ]+)"', s)
    box = [float(x) for x in vb.group(1).split()] if vb else None
    print(f'  SVG {len(s)} 字符  viewBox={vb.group(1) if vb else "无"}')

    if box:
        x0, y0, w, h = box[0], box[1], box[2], box[3]
        xs, ys = [], []
        for m in re.finditer(r'\b(?:x|cx)="([\d.\-]+)"', s):
            xs.append(float(m.group(1)))
        for m in re.finditer(r'\b(?:y|cy)="([\d.\-]+)"', s):
            ys.append(float(m.group(1)))
        # 矩形宽高也要算
        for m in re.finditer(r'\bx="([\d.\-]+)"\s+y="([\d.\-]+)"\s+width="([\d.\-]+)"',
                             s):
            xs.append(float(m.group(1)) + float(m.group(3)))
        out = [v for v in xs if v < x0 - 1 or v > x0 + w + 1]
        outy = [v for v in ys if v < y0 - 1 or v > y0 + h + 1]
        print(f'  x 越界 {len(out)} 处，y 越界 {len(outy)} 处'
              f'{"  ← 有元素画出画布" if (out or outy) else "  ← 都在画布内"}')

    texts = re.findall(r'<text[^>]*>([^<]+)</text>', s)
    longest = max((t for t in texts), key=len) if texts else ''
    print(f'  文字 {len(texts)} 条，最长 {len(longest)} 字：{longest[:40]}')


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, png_url, svg_url in CHARTS:
        print(f'== {name} ==')
        try:
            check_png(name, fetch(png_url))
        except Exception as e:
            print(f'  PNG 失败: {e}')
        try:
            check_svg(name, fetch(svg_url))
        except Exception as e:
            print(f'  SVG 失败: {e}')
        print()
    return 0


if __name__ == '__main__':
    sys.exit(main())
