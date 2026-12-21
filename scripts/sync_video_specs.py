# -*- coding: utf-8 -*-
"""视频重渲染后同步文档里的规格数字。

老片子：178 秒 / 52MB（画面写「10 个工具」）
新片子：179 秒 / 77MB（画面写「12 个工具」）

为什么是 179 而不是 180：composition 原来总长 180，正好卡在「3 分钟以内」的边界上，
压到 179 留 1 秒余量。最后一句配音到 178.98 秒结束，179 放得下，不会切字。
"""

from pathlib import Path

SUB = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\提交材料\DEMO-交付链队-交付链')
CODE = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\chatgpt-最新demo不同版本材料1-2-3\4\jiaofulian-final')

# (文件, 旧, 新)
FIX = [
    (SUB / 'README.md',
     '178 秒 / 1080P / 中文配音 / 52MB',
     '179 秒 / 1080P / 中文配音 / 77MB'),
    (SUB / 'README.md',
     '178 秒 / 1920×1080 / H.264 + AAC 中文配音 / 52MB',
     '179 秒 / 1920×1080 / H.264 + AAC 中文配音 / 77MB'),
    (SUB / 'docs/architecture.md',
     'demo_video.mp4（178 秒 / 1080P）',
     'demo_video.mp4（179 秒 / 1080P）'),
    (SUB / 'demo/README_录制说明.md',
     '178 秒 / 1920×1080 / H.264 + AAC / 51MB',
     '179 秒 / 1920×1080 / H.264 + AAC / 77MB'),
    (SUB / 'demo/README_录制说明.md',
     '合成 178 秒的片子',
     '合成 179 秒的片子'),
    (SUB / 'presentation/build_defense_v2.py',
     '178 秒 / 1080P / 中文配音，10 个场景',
     '179 秒 / 1080P / 中文配音，10 个场景'),
    (SUB / 'presentation/build_defense_v2.py',
     '178 秒演示视频',
     '179 秒演示视频'),
    (CODE / 'docs/KNOWN_GAPS.md',
     '178 秒 / 1080P / 中文配音 / 51MB，9 个场景',
     '179 秒 / 1080P / 中文配音 / 77MB，10 个场景'),
    (CODE / 'docs/V2_融合交付说明.md',
     '178 秒 / 1080P / 中文配音',
     '179 秒 / 1080P / 中文配音'),
]


def main() -> int:
    ok = 0
    for f, old, new in FIX:
        if not f.is_file():
            print(f'  缺 {f.name}')
            continue
        t = f.read_text(encoding='utf-8')
        if old not in t:
            print(f'  未匹配 {f.name}: {old[:40]}')
            continue
        f.write_text(t.replace(old, new), encoding='utf-8')
        print(f'  改 {f.name}')
        ok += 1
    print(f'\n共 {ok} 处')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
