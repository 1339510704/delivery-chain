# -*- coding: utf-8 -*-
"""找出 index.html 里那个多余的 </div>。

用 HTMLParser 走一遍，记每个 div 的开闭位置，打印出栈深为负的地方
（即没有对应开标签的闭标签），以及文件末尾还剩几个没闭合的开标签。
"""

import sys
from html.parser import HTMLParser
from pathlib import Path

HTML = Path(sys.argv[1] if len(sys.argv) > 1 else
            r'E:\Desktop\Ai\04_参赛\华为创新智能体\delivery-chain\web\index.html')
text = HTML.read_text(encoding='utf-8')


class Tracker(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.raw = raw
        self.stack = []
        self.orphans = []

    def _line(self):
        return self.raw.count('\n', 0, self.getpos()[1]) + 1

    def handle_starttag(self, tag, attrs):
        if tag in ('div', 'section', 'aside', 'main', 'header', 'table',
                   'tbody', 'thead', 'tr', 'td', 'th', 'ul', 'li', 'script',
                   'style', 'body', 'html', 'head'):
            self.stack.append((tag, self.getpos()))

    def handle_endtag(self, tag):
        if tag not in ('div', 'section', 'aside', 'main', 'header', 'table',
                       'tbody', 'thead', 'tr', 'td', 'th', 'ul', 'li', 'script',
                       'style', 'body', 'html', 'head'):
            return
        # 往上找最近的同名开标签
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return
        self.orphans.append((tag, self.getpos()))


t = Tracker(text)
t.feed(text)

print(f'  多余的闭标签：{len(t.orphans)} 个')
for tag, pos in t.orphans[:5]:
    line, col = pos
    ctx = text[max(0, col - 120):col + 20].replace('\n', ' ')
    print(f'    </{tag}> 在 offset {col}，前文：…{ctx[-130:]}')

print(f'  末尾未闭合：{len(t.stack)} 个')
for tag, pos in t.stack[-5:]:
    line, col = pos
    ctx = text[max(0, col - 90):col + 30].replace('\n', ' ')
    print(f'    <{tag}> 在 offset {col}：…{ctx}')
