# -*- coding: utf-8 -*-
"""把「交期决策引擎」页从纯文字说明改成三张真图。

改之前这一页只有四段静态文案（决策链路 4 步、可解释性要求 4 条），
一张图没有、一个按钮没有；而 app/charts.py 明明已经能画 RCCP 负荷、
工序甘特、插单三方案对比，server.py 也已经有 /api/chart/* 四个端点，
web/viz.html 也能画——但主界面连个链接都没指向它，等于做了没人看得见。

改法：这一页直接放三张图，数据来自同一份 data/*.csv 与 engine/，
和工具调用、MCP 返回用的是同一套算法。顺带删掉那句「不会把历史初赛
算法冒充为当前生产排程引擎」——engine/ 早就接进主链路了，这话现在是错的。
"""

from pathlib import Path

HTML = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\delivery-chain\web\index.html')

CSS = (
    '.viz{position:relative;border-radius:10px;overflow:hidden;background:#f7fafd;min-height:140px}'
    '.viz img{display:block;width:100%;height:auto;opacity:0;transition:opacity .35s ease}'
    '.viz img.ready{opacity:1}'
    '.vizload{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;'
    'color:var(--muted);font-size:13px;pointer-events:none}'
    '.num{width:132px;padding:8px 10px;border:1px solid var(--line);border-radius:8px;'
    'font:inherit;color:var(--ink)}'
    '@media(max-width:900px){.viz{overflow-x:auto}.viz img{min-width:720px}}'
)

JS = (
    'function vizLoad(id,url){var img=$(id);if(!img)return;'
    'var box=img.parentNode,ld=box.querySelector(".vizload");'
    'img.classList.remove("ready");'
    'if(ld){ld.style.display="flex";ld.textContent="正在算…"}'
    'img.onload=function(){img.classList.add("ready");if(ld)ld.style.display="none"};'
    'img.onerror=function(){if(ld){ld.style.display="flex";'
    'ld.textContent="图没出来，检查本地服务是否在跑"}};'
    'img.src=url+(url.indexOf("?")>-1?"&":"?")+"t="+Date.now()}'
    'function loadCharts(which){'
    'if(which!=="insert"){'
    'vizLoad("chartRccp","/api/chart/rccp?format=svg");'
    'vizLoad("chartGantt","/api/chart/gantt?format=svg&iters=200")}'
    'if(which==="insert"||which===true){'
    'var q=($("insQty")&&$("insQty").value)||80000;'
    'vizLoad("chartInsert","/api/chart/insert?format=svg&qty="'
    '+encodeURIComponent(q)+"&due=2026-11-19")}}'
)

SECTION = (
    '<section class="page" id="decision">'
    '<div class="heading"><div><h1>交期决策引擎</h1>'
    '<div class="sub">同一套 engine/ 真算出来的三张图：粗排看吃不吃得下、细排看谁先谁后、插单看挤谁。</div></div>'
    '<div><button class="btn secondary" onclick="loadCharts()">重跑一遍</button></div></div>'
    '<div class="notice">这三张图的数据来自 <b>data/*.csv + engine/</b>，'
    '和 Agent 调工具、MCP 返回用的是同一套算法，不是示意图。'
    '排程是工序级有限产能 + 模拟退火；85% 红线由排队论 Kingman 公式给出；'
    '插单用 Pareto 支配剔除明确更差的方案。</div>'

    '<div class="card section">'
    '<h3>① 粗排：这一周瓶颈吃不吃得下</h3>'
    '<div class="sub" style="margin-bottom:12px">按瓶颈机台的周能力算负荷率。'
    '负荷率越接近 100%，等待时间不是线性涨而是爆炸式涨——'
    'ρ=85% 时等待放大 5.67 倍，90% 是 9 倍，95% 是 19 倍。所以红线定在 85%，不是拍的。</div>'
    '<div class="viz"><img id="chartRccp" alt="RCCP 负荷图"><div class="vizload">正在算…</div></div>'
    '</div>'

    '<div class="card section">'
    '<h3>② 细排：工序级有限产能排程</h3>'
    '<div class="sub" style="margin-bottom:12px">每台机台一行，工序块按时间排开，'
    '深色段是换型。模拟退火在 10 天窗口内找总成本更低的排法，'
    '排出来的解再用 CP-SAT 定界核对最优性。</div>'
    '<div class="viz"><img id="chartGantt" alt="工序级甘特图"><div class="vizload">正在算…</div></div>'
    '</div>'

    '<div class="card section">'
    '<div class="heading" style="margin-bottom:10px">'
    '<div><h3 style="margin:0">③ 插单：挤谁、花多少、怎么选</h3>'
    '<div class="sub">同一张插单按「保交期 / 降级排队 / 拒单」各真排一遍，'
    '算受影响订单总推迟天数与额外成本两个目标，Pareto 支配剔掉明确更差的，只把前沿摆给你。</div></div>'
    '<div style="display:flex;gap:8px;align-items:center">'
    '<input id="insQty" class="num" type="number" value="80000" placeholder="插单数量">'
    '<button class="btn" onclick="loadCharts(\'insert\')">试算这张单</button></div></div>'
    '<div class="viz"><img id="chartInsert" alt="插单三方案对比"><div class="vizload">点「试算这张单」跑一次</div></div>'
    '</div>'

    '<div class="card section"><h3>可解释性要求</h3><ul>'
    '<li>分别展示客户要求交期、原始承诺、当前承诺、APS 计划完工和 MES 预计完工。</li>'
    '<li>区分模型推算、供应商正式确认和人工确认日期。</li>'
    '<li>硬约束不可被 Agent 自行覆盖；缺少关键数据时明确降级或阻断。</li>'
    '<li>MES 预计变化触发风险分析，不自动修改客户承诺。</li>'
    '</ul></div>'
    '</section>'
)


def main() -> int:
    t = HTML.read_text(encoding='utf-8')
    orig = t

    # 1) CSS
    assert '.viz{' not in t, 'CSS 好像已经加过了'
    t = t.replace('</style>', CSS + '</style>', 1)

    # 2) 整段替换 decision 页
    start = t.index('<section class="page" id="decision">')
    end = t.index('</section>', start) + len('</section>')
    t = t[:start] + SECTION + t[end:]

    # 3) show() 里那个空的 if
    assert "if(p==='decision'){}" in t, 'show() 里的 decision 分支没找到'
    t = t.replace("if(p==='decision'){}", "if(p==='decision')loadCharts();", 1)

    # 4) 注入 JS
    anchor = 'const $=id=>document.getElementById(id);'
    assert anchor in t, 'JS 锚点没找到'
    t = t.replace(anchor, anchor + JS, 1)

    HTML.write_text(t, encoding='utf-8')
    print(f'  原 {len(orig)} 字符 → 现 {len(t)} 字符（+{len(t) - len(orig)}）')
    print('  已改：CSS / decision 页 / show() 分支 / JS 函数')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
