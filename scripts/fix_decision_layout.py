# -*- coding: utf-8 -*-
"""按 check_design 的清单修 decision 页的排版问题。

量出来的 7 个问题：
1-3. 三处 11px 小字（侧栏品牌小字、底部说明、右上状态胶囊）—— 抬到 12px
4-6. 说明文字一行 47 / 66 / 53 字，超了 45 字的舒适线 —— 给这些块加 max-width
7.   「试算这张单」按钮被挤成 5 行 —— 按钮不换行，右侧控件区不参与收缩，
     左边标题区允许收缩，并把插单那段的标题和控件改成上下两行

只动这几处，不碰别的页。
"""

from pathlib import Path

HTML = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\delivery-chain\web\index.html')

CSS_ADD = (
    '.brand small{font-size:12px}'
    '.sidefoot{font-size:12px}'
    '.pill{font-size:12px}'
    '.btn{white-space:nowrap}'
    '.card .sub,.notice{max-width:44em}'
    '.vizhead{display:flex;gap:8px;align-items:center;flex-shrink:0}'
)

OLD_SUB1 = (
    '<div class="sub" style="margin-bottom:12px">按瓶颈机台的周能力算负荷率。'
    '负荷率越接近 100%，等待时间不是线性涨而是爆炸式涨——'
    'ρ=85% 时等待放大 5.67 倍，90% 是 9 倍，95% 是 19 倍。所以红线定在 85%，不是拍的。</div>'
)

NEW_SUB1 = (
    '<div class="sub" style="margin-bottom:12px">按瓶颈机台周能力算负荷率。'
    '越接近 100%，等待不是线性涨而是爆炸式涨：ρ=85% 放大 5.67 倍，90% 是 9 倍，'
    '95% 是 19 倍。85% 这条红线就是这么来的。</div>'
)

OLD_HEAD3 = (
    '<div class="heading" style="margin-bottom:10px">'
    '<div><h3 style="margin:0">③ 插单：挤谁、花多少、怎么选</h3>'
    '<div class="sub">同一张插单按「保交期 / 降级排队 / 拒单」各真排一遍，'
    '算受影响订单总推迟天数与额外成本两个目标，Pareto 支配剔掉明确更差的，只把前沿摆给你。</div></div>'
    '<div style="display:flex;gap:8px;align-items:center">'
    '<input id="insQty" class="num" type="number" value="80000" placeholder="插单数量">'
    '<button class="btn" onclick="loadCharts(\'insert\')">试算这张单</button></div></div>'
)

NEW_HEAD3 = (
    '<h3 style="margin:0">③ 插单：挤谁、花多少、怎么选</h3>'
    '<div class="sub" style="margin-bottom:10px">同一张插单按「保交期 / 降级排队 / 拒单」各真排一遍，'
    '算受影响订单总推迟天数与额外成本两个目标，Pareto 支配剔掉明确更差的，只把前沿摆给你。</div>'
    '<div class="vizhead" style="margin-bottom:12px">'
    '<input id="insQty" class="num" type="number" value="80000" placeholder="插单数量">'
    '<button class="btn" onclick="loadCharts(\'insert\')">试算这张单</button></div>'
)


def main() -> int:
    t = HTML.read_text(encoding='utf-8')
    n = 0

    if '.vizhead{' not in t:
        t = t.replace('</style>', CSS_ADD + '</style>', 1)
        n += 1
        print('  + CSS：小字抬到 12px / 按钮不换行 / 说明块限宽')

    if OLD_SUB1 in t:
        t = t.replace(OLD_SUB1, NEW_SUB1, 1)
        n += 1
        print('  ~ ① 粗排说明缩短')

    if OLD_HEAD3 in t:
        t = t.replace(OLD_HEAD3, NEW_HEAD3, 1)
        n += 1
        print('  ~ ③ 插单标题与控件改成上下排，按钮不再被挤')

    HTML.write_text(t, encoding='utf-8')
    print(f'  共改 {n} 处')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
