# -*- coding: utf-8 -*-
"""重新打提交包 zip。

包内结构：DEMO-交付链队-交付链/...（解压后是一个同名目录）
排除：__pycache__、*.pyc、.DS_Store、Thumbs.db、临时文件
打完做 testzip 完整性检查，并核对条目数。
"""

import sys
import zipfile
from pathlib import Path

SUB = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\提交材料\DEMO-交付链队-交付链')
ZIP = SUB.parent / 'DEMO-交付链队-交付链.zip'

EXCLUDE_DIRS = {'__pycache__', '.pytest_cache', '.ipynb_checkpoints'}
EXCLUDE_FILES = {'.DS_Store', 'Thumbs.db', 'desktop.ini'}
EXCLUDE_SUFFIX = {'.pyc', '.pyo'}


def main() -> int:
    if not SUB.is_dir():
        print('提交包目录不存在')
        return 1

    files = []
    for p in sorted(SUB.rglob('*')):
        if not p.is_file():
            continue
        if any(part in EXCLUDE_DIRS for part in p.parts):
            continue
        if p.name in EXCLUDE_FILES or p.suffix in EXCLUDE_SUFFIX:
            continue
        files.append(p)

    if ZIP.exists():
        ZIP.unlink()

    with zipfile.ZipFile(ZIP, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in files:
            arc = Path(SUB.name) / p.relative_to(SUB)
            zf.write(p, arc.as_posix())

    size_mb = ZIP.stat().st_size / 1024 / 1024
    with zipfile.ZipFile(ZIP) as zf:
        bad = zf.testzip()
        count = len(zf.namelist())

    print(f'  条目 {count} 个，{size_mb:.1f} MB')
    print(f'  完整性: {"损坏 " + bad if bad else "OK"}')
    return 0 if not bad else 1


if __name__ == '__main__':
    raise SystemExit(main())
