# -*- coding: utf-8 -*-
"""统计每个测试文件的用例数，用来对齐文档里的分类明细。"""

import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

suite = unittest.TestLoader().discover(str(ROOT / 'tests'))
counter = Counter()


def walk(s):
    for t in s:
        if isinstance(t, unittest.TestSuite):
            walk(t)
        else:
            counter[t.__class__.__module__] += 1


walk(suite)

total = 0
for mod, n in sorted(counter.items()):
    print(f'  {mod:<30} {n:>3}')
    total += n
print(f'  {"合计":<30} {total:>3}')
