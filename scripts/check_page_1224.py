# -*- coding: utf-8 -*-
"""检查 index.html 改完之后还站得住：结构、JS 语法、图表引用。

把 <script> 块抽出来交给 node --check 过一遍语法，再数关键节点出现次数。
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\delivery-chain')
HTML = ROOT / 'web' / 'index.html'
JS_OUT = ROOT / 'logs' / '_check_page.js'
NODE = r'C:\Program Files\nodejs\node.exe'

h = HTML.read_text(encoding='utf-8')

blocks = re.findall(r'<script>(.*?)</script>', h, re.S)
JS_OUT.parent.mkdir(parents=True, exist_ok=True)
JS_OUT.write_text('\n'.join(blocks), encoding='utf-8')

print(f'  script 块 {len(blocks)} 个，共 {sum(len(b) for b in blocks)} 字符')
print(f'  id="decision" 出现 {h.count(chr(34) + "decision" + chr(34))} 次')
print(f'  loadCharts 出现 {h.count("loadCharts")} 次')
print(f'  图表 img: rccp={h.count("chartRccp")} '
      f'gantt={h.count("chartGantt")} insert={h.count("chartInsert")}')
print(f'  <section> 共 {h.count("<section")} 个，</section> 共 {h.count("</section>")} 个')
print(f'  <div> 共 {h.count("<div")} 个，</div> 共 {h.count("</div>")} 个')

r = subprocess.run([NODE, '--check', str(JS_OUT)], capture_output=True, text=True)
if r.returncode == 0:
    print('  JS 语法 OK')
else:
    print('  JS 语法报错：')
    print('   ' + (r.stderr or '').strip()[:400])
sys.exit(r.returncode)
