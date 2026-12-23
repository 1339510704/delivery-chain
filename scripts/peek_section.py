# -*- coding: utf-8 -*-
"""把 index.html 里指定 id 的 <section> 完整打印出来。"""

import re
import sys
from pathlib import Path

HTML = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\delivery-chain\web\index.html')
text = HTML.read_text(encoding='utf-8')

for sid in (sys.argv[1:] or ['decision']):
    m = re.search(r'<section class="page" id="%s">(.*?)</section>' % re.escape(sid),
                  text, re.S)
    print(f'===== #{sid} =====')
    print(m.group(1) if m else '  没找到')
    print()
