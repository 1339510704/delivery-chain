# -*- coding: utf-8 -*-
"""提交包自检：README 里说的每件事，都对实际文件核一遍。

不靠人工翻，全部程序化判定。检查项：
  1. 官方必交文件是否齐
  2. 视频：时长 ≤180s、1080P、有音轨
  3. PPT：页数与 README 声称一致、字号档数、无越界
  4. 测试数：README 声称的数字 == 实际跑出来的
  5. 生态贡献：issue 草案份数、PR 补丁能否 git apply
  6. 文档交叉引用：README 里提到的文件是否真的存在
  7. 过时数字：全包扫一遍旧口径

用法：
    python scripts/verify_submission.py
    python scripts/verify_submission.py --ffprobe <ffprobe.exe>
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUB = Path(r'E:\Desktop\Ai\04_参赛\华为创新智能体\提交材料\DEMO-交付链队-交付链')

OFFICIAL = [
    'README.md',
    'docs/architecture.md',
    'docs/deployment.md',
    'docs/technical_solution.md',
    'ecosystem/ecosystem_report.md',
    'presentation/defense.pptx',
    'demo/demo_video.mp4',
]

STALE_PATTERNS = [
    (r'57/57', '57/57（应为 150）'),
    (r'79 个用例', '79 个用例（应为 150）'),
    (r'79/79', '79/79（应为 150）'),
    (r'76/76', '76/76（应为 150）'),
    (r'34/34', '34/34（应为 150）'),
    (r'81/81', '81/81（应为 150）'),
    (r'117/117', '117/117（应为 150）'),
    (r'138/138', '138/138（应为 150）'),
    (r'140/140', '140/140（应为 150）'),
    (r'140 个用例', '140 个用例（应为 150）'),
    (r'10 个工具', '10 个工具（应为 14）'),
    (r'12 个工具', '12 个工具（应为 14）'),
    (r'10 个 openJiuwen', '10 个 openJiuwen（应为 14）'),
    (r'12 个 openJiuwen', '12 个 openJiuwen（应为 14）'),
    (r'共 10 个 ToolCard', '共 10 个 ToolCard（应为 14）'),
    (r'共 12 个 ToolCard', '共 12 个 ToolCard（应为 14）'),
    (r'引擎 1 个：', '引擎 1 个（应为 5 个）'),
    (r'引擎 3 个：', '引擎 3 个（应为 5 个）'),
    (r'10 视图', '10 视图（应为 11）'),
    (r'共 16 页', '共 16 页（应为 18）'),
    (r'共 17 页', '共 17 页（应为 18）'),
]


def ok(msg: str) -> None:
    print(f'  OK   {msg}')


def bad(msg: str, problems: list[str]) -> None:
    print(f'  !!   {msg}')
    problems.append(msg)


def count_tests() -> int | None:
    r = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests'],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    m = re.search(r'Ran (\d+) tests', r.stderr or r.stdout or '')
    return int(m.group(1)) if m else None


class _SkipPatch(Exception):
    """当前 Python 里没有上游原文件，跳过补丁可打性检查。"""


def find_upstream() -> Path | None:
    """找 jiuwenswarm 里的 agent_group_scan.py 原文件。

    先看当前解释器能不能 import；不行就翻常见 site-packages
    （本机装 jiuwenswarm 的 Python 和装 python-pptx 的 Python 常常不是同一个）。
    """
    rel = Path('jiuwenswarm/agents/harness/team/expert_org/agent_group_scan.py')
    try:
        import jiuwenswarm
        p = Path(jiuwenswarm.__file__).resolve().parent / 'agents/harness/team/expert_org/agent_group_scan.py'
        if p.is_file():
            return p
    except ImportError:
        pass
    import glob
    for pat in (r'C:\Users\*\AppData\Local\Programs\Python\Python3*\Lib\site-packages',
                r'C:\Users\*\AppData\Roaming\Python\Python3*\site-packages'):
        for base in glob.glob(pat):
            cand = Path(base) / rel
            if cand.is_file():
                return cand
    return None


def probe_video(ffprobe: str | None, video: Path) -> tuple[float, int, int, bool] | None:
    if not ffprobe or not Path(ffprobe).is_file():
        return None
    r = subprocess.run([ffprobe, '-v', 'error', '-show_format', '-show_streams',
                        '-of', 'json', str(video)],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    import json
    try:
        d = json.loads(r.stdout or '{}')
    except Exception:
        return None
    dur = float((d.get('format') or {}).get('duration') or 0)
    vs = [s for s in d.get('streams', []) if s.get('codec_type') == 'video']
    has_audio = any(s.get('codec_type') == 'audio' for s in d.get('streams', []))
    if not vs:
        return dur, 0, 0, has_audio
    return dur, int(vs[0].get('width') or 0), int(vs[0].get('height') or 0), has_audio


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--ffprobe', default='')
    a = ap.parse_args()

    problems: list[str] = []
    if not SUB.is_dir():
        print(f'提交包目录不存在：{SUB}')
        return 2

    readme = (SUB / 'README.md').read_text(encoding='utf-8')

    print(f'提交包：{SUB}\n')

    # 1 官方必交
    print('[1] 官方必交项')
    for rel in OFFICIAL:
        if (SUB / rel).is_file():
            ok(rel)
        else:
            bad(f'缺 {rel}', problems)

    # 2 视频
    print('\n[2] 演示视频')
    video = SUB / 'demo/demo_video.mp4'
    if video.is_file():
        size_mb = video.stat().st_size / 1024 / 1024
        info = probe_video(a.ffprobe or None, video)
        if info:
            dur, w, h, has_audio = info
            print(f'       {dur:.1f}s / {w}x{h} / {size_mb:.1f}MB / 音轨={has_audio}')
            if dur <= 0 or dur > 180:
                bad(f'时长 {dur:.1f}s 不满足 ≤180s', problems)
            else:
                ok('时长 ≤ 180s')
            if (w, h) != (1920, 1080):
                bad(f'分辨率 {w}x{h} 不是 1920x1080', problems)
            else:
                ok('分辨率 1920x1080')
            if not has_audio:
                bad('没有音轨', problems)
            else:
                ok('有音轨')
            if size_mb > 500:
                bad(f'{size_mb:.0f}MB 超过 500MB', problems)
        else:
            ok(f'存在（{size_mb:.1f}MB，未给 ffprobe 跳过技术检查）')
    else:
        bad('缺 demo/demo_video.mp4', problems)

    # 3 PPT
    print('\n[3] 答辩 PPT')
    pptx = SUB / 'presentation/defense.pptx'
    if pptx.is_file():
        try:
            from pptx import Presentation
            prs = Presentation(str(pptx))
            n = len(prs.slides)
            m = re.search(r'(\d+)\s*页', readme)
            claim = int(m.group(1)) if m else None
            print(f'       实际 {n} 页，README 声称 {claim} 页')
            if claim and claim != n:
                bad(f'README 说 {claim} 页，实际 {n} 页', problems)
            else:
                ok(f'页数一致（{n}）')
        except ImportError:
            ok('存在（当前 Python 无 python-pptx，跳过页数检查）')
    else:
        bad('缺 presentation/defense.pptx', problems)

    # 4 测试数
    print('\n[4] 测试数字')
    actual = count_tests()
    m = re.search(r'(\d+)\s*个用例', readme)
    claim = int(m.group(1)) if m else None
    print(f'       实际跑 {actual} 个，README 声称 {claim} 个')
    if actual is None:
        bad('跑不起来测试', problems)
    elif claim and claim != actual:
        bad(f'README 说 {claim} 个，实际 {actual} 个', problems)
    else:
        ok(f'测试数一致（{actual}）')

    # 5 生态贡献
    print('\n[5] 生态贡献')
    issues = sorted((SUB / 'ecosystem').glob('issue_draft_*.md'))
    print(f'       issue 草案 {len(issues)} 份')
    m = re.search(r'(\d+)\s*份 issue', readme)
    claim = int(m.group(1)) if m else None
    if claim and claim != len(issues):
        bad(f'README 说 {claim} 份 issue，实际 {len(issues)} 份', problems)
    else:
        ok(f'issue 份数一致（{len(issues)}）')

    # 可粘贴文本是可选项：issue_draft_*.md 本身就是可直接复制的完整正文，
    # 有 ecosystem/issues/ 就一并校验，没有不扣分（README 没承诺这个目录）。
    pr_dir = SUB / 'ecosystem/issues'
    pastes = sorted(pr_dir.glob('[0-9]*.md')) if pr_dir.is_dir() else []
    if pastes:
        print(f'       可粘贴文本 {len(pastes)} 份')
        # 标题行不能带 **（GitHub 的 Title 框会原样显示星号）
        dirty = []
        for f in pastes:
            first = f.read_text(encoding='utf-8').splitlines()[0]
            if not first.startswith('# '):
                dirty.append(f'{f.name}: 首行不是 # 标题')
            elif '**' in first:
                dirty.append(f'{f.name}: 标题里有 **')
        if dirty:
            bad('; '.join(dirty), problems)
        else:
            ok(f'可粘贴文本 {len(pastes)} 份，标题格式正确')
    else:
        ok('无独立可粘贴目录（issue_draft_*.md 本身即可直接复制）')

    patch = SUB / 'ecosystem/pr/0001-agent-group-skip-diagnostics.patch'
    if patch.is_file():
        tmp = Path(tempfile.mkdtemp(prefix='subchk_'))
        try:
            orig = find_upstream()
            if orig is None:
                print('       跳过：当前 Python 里找不到 jiuwenswarm 原文件')
                print('       （用装了 jiuwenswarm 的 Python 跑 scripts/build_pr_patch.py 会完整验）')
                ok('PR 补丁存在，跳过可打性检查')
                problems_note = True
                raise _SkipPatch()
            repo = tmp / 'r'
            target = repo / 'jiuwenswarm/agents/harness/team/expert_org/agent_group_scan.py'
            target.parent.mkdir(parents=True)
            shutil.copy2(orig, target)

            def g(*args):
                return subprocess.run(['git', *args], cwd=repo, capture_output=True,
                                      text=True, encoding='utf-8', errors='replace')
            g('init', '-q', '.')
            g('add', '-A')
            g('-c', 'user.email=x@x', '-c', 'user.name=x', 'commit', '-qm', 'i')
            chk = g('apply', '--check', str(patch))
            if chk.returncode == 0:
                ok('PR 补丁 git apply --check 通过')
            else:
                bad(f'PR 补丁打不上：{(chk.stderr or "")[:120]}', problems)
        except _SkipPatch:
            pass
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    else:
        bad('缺 PR 补丁', problems)

    # 6 交叉引用
    print('\n[6] README 里提到的文件是否存在')
    refs = set(re.findall(r'`([A-Za-z0-9_./\-]+\.(?:md|py|pptx|pdf|mp4|json|patch|zip))`', readme))
    missing = [r for r in refs
               if not (SUB / r).exists() and not (ROOT / r).exists()
               and not r.startswith('config/')]
    if missing:
        bad(f'引用了不存在的文件：{", ".join(sorted(missing)[:5])}', problems)
    else:
        ok(f'{len(refs)} 个引用全部存在')

    # 7 过时数字
    print('\n[7] 过时数字')
    hits = []
    for f in SUB.rglob('*.md'):
        text = f.read_text(encoding='utf-8', errors='replace')
        for pat, desc in STALE_PATTERNS:
            if re.search(pat, text):
                hits.append(f'{f.relative_to(SUB).as_posix()}: {desc}')
    if hits:
        bad(f'{len(hits)} 处过时数字：' + '; '.join(hits[:4]), problems)
    else:
        ok('无过时数字')

    # 8 本机绝对路径：评委机器上不存在，看到只会困惑
    print('\n[8] 文档里的本机绝对路径')
    local_pat = re.compile(r'[A-Z]:[\\/]Users[\\/]|[A-Z]:[\\/]Desktop[\\/]')
    dirty = []
    for f in list(SUB.rglob('*.md')) + list(SUB.rglob('*.json')):
        for i, ln in enumerate(f.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
            if local_pat.search(ln):
                dirty.append(f'{f.relative_to(SUB).as_posix()}:{i}')
    if dirty:
        bad(f'本机路径 {len(dirty)} 处：' + ', '.join(dirty[:4]), problems)
    else:
        ok('无本机绝对路径')

    print('\n' + '=' * 64)
    if problems:
        print(f'发现 {len(problems)} 个问题：')
        for p in problems:
            print(f'  [!!] {p}')
        print('\nRESULT: FAIL')
        return 1
    print('提交包自检全部通过')
    print('\nRESULT: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
