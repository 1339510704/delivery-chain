# -*- coding: utf-8 -*-
"""Agent 调度页跑完之后，把全过程画成一张图。

原来跑完只有文本时间线（一步步的工具名、耗时、为什么调），
而 app/charts.py 早就能把同一串步骤画成横向时间线图，
server.py 也已经有 POST /api/chart/flow 端点（输入就是 /api/agent/run 的返回，
不重跑一遍 Agent）。这里把它接上。
"""

import re
from pathlib import Path

HTML = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\delivery-chain\web\index.html')

OLD_TAIL = (
    '<div class="footnote">数据来源：${esc((r.sources||[]).join(\' / \')||\'—\')}'
    ' · 每一步都可在下方「最近调用」里核对</div>`;'
)

NEW_TAIL = (
    '<div class="footnote">数据来源：${esc((r.sources||[]).join(\' / \')||\'—\')}'
    ' · 每一步都可在下方「最近调用」里核对</div>'
    '<h3 style="margin:16px 0 8px">全过程</h3>'
    '<div class="viz" id="dispFlow"><div class="vizload">正在画全过程…</div></div>`;'
)

CALL_RE = re.compile(r'(await loadDispatch\(\);\s*)(\}catch\()')
CALL_REPL = r'\1drawFlow(r,q);\n   \2'

FLOW_FN = (
    'function drawFlow(run,q){'
    'var box=$("dispFlow");if(!box)return;'
    'fetch("/api/chart/flow",{method:"POST",headers:{"Content-Type":"application/json"},'
    'body:JSON.stringify({steps:run.steps||[],question:run.question||q||"",'
    'intent_label:run.intent_label||"",total_ms:run.total_ms||0,format:"svg"})})'
    '.then(function(x){if(!x.ok)throw new Error("HTTP "+x.status);return x.blob()})'
    '.then(function(b){if(box.dataset.url)URL.revokeObjectURL(box.dataset.url);'
    'var u=URL.createObjectURL(b);box.dataset.url=u;'
    'box.innerHTML=\'<img class="ready" src="\'+u+\'" alt="Agent 全过程时间线">\'})'
    '.catch(function(){box.innerHTML=\'<div class="vizload">图没出来（服务端画图失败）</div>\'})}'
)


def main() -> int:
    t = HTML.read_text(encoding='utf-8')

    assert OLD_TAIL in t, '调度结果模板的末尾没找到'
    t = t.replace(OLD_TAIL, NEW_TAIL, 1)

    t, n = CALL_RE.subn(CALL_REPL, t, count=1)
    assert n == 1, 'await loadDispatch() 那段没找到'

    anchor = 'function apiKind(name){'
    assert anchor in t, 'apiKind 锚点没找到'
    t = t.replace(anchor, FLOW_FN + '\n' + anchor, 1)

    HTML.write_text(t, encoding='utf-8')
    print('  已接：调度页跑完自动画全过程图')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
