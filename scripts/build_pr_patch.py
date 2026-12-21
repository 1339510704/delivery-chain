# -*- coding: utf-8 -*-
"""生成并验证 openJiuwen 上游补丁（agent_group 静默跳过 → 可诊断）。

做三件事，都不碰本机已装的 jiuwenswarm：
1. 拿 site-packages 里的原文件 + 我们改好的版本，生成 git 可用的 unified diff
2. 编译改好的版本，确认语法没问题
3. 在临时目录搭真实场景跑一遍，验证：
   - 行为跟原来一致（只返回合法包）
   - 名字对不上时 on_skip 会回调、logger 会 WARNING
   - 非 agent_group 目录不会刷屏（只 DEBUG）

用法: python scripts/build_pr_patch.py
"""

from __future__ import annotations

import difflib
import importlib.util
import logging
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATCHED = ROOT / 'ecosystem' / 'pr' / '_work' / 'agent_group_scan.py'
OUT_DIR = ROOT / 'ecosystem' / 'pr'
UPSTREAM_REL = 'jiuwenswarm/agents/harness/team/expert_org/agent_group_scan.py'


def find_upstream() -> Path:
    """在本机已装的 jiuwenswarm 里找原文件（只读，不修改）。"""
    try:
        import jiuwenswarm
    except ImportError:
        raise SystemExit('本机没装 jiuwenswarm，找不到上游原文件')
    p = Path(jiuwenswarm.__file__).resolve().parent / 'agents/harness/team/expert_org/agent_group_scan.py'
    if not p.is_file():
        raise SystemExit(f'上游文件不存在：{p}')
    return p


def make_patch(orig: Path, new: Path) -> str:
    a = orig.read_text(encoding='utf-8').splitlines(keepends=True)
    b = new.read_text(encoding='utf-8').splitlines(keepends=True)
    diff = difflib.unified_diff(
        a, b,
        fromfile='a/' + UPSTREAM_REL,
        tofile='b/' + UPSTREAM_REL,
        n=3,
    )
    return ''.join(diff)


def check_compiles(new: Path) -> None:
    import py_compile
    py_compile.compile(str(new), doraise=True)
    print('  编译：通过')


def behavior_test(new: Path) -> bool:
    """在临时目录搭场景，验证补丁行为。"""
    tmp = Path(tempfile.mkdtemp(prefix='agscan_'))
    try:
        root = tmp / 'roots' / 'local'
        root.mkdir(parents=True)

        def mk(dirname: str, payload: dict) -> None:
            d = root / dirname
            d.mkdir()
            import json
            (d / 'manifest.json').write_text(
                json.dumps(payload, ensure_ascii=False), encoding='utf-8')

        mk('good-team', {'name': 'good-team', 'package_type': 'agent_group'})
        mk('bad-dir-name', {'name': '交付链专家团', 'package_type': 'agent_group'})
        mk('not-a-group', {'name': 'not-a-group', 'package_type': 'agent_template'})
        (root / 'plain-folder').mkdir()

        spec = importlib.util.spec_from_file_location('agscan_patched', new)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        skips: list[tuple[str, str]] = []
        records: list[tuple[int, str]] = []

        class Capture(logging.Handler):
            def emit(self, record):
                records.append((record.levelno, record.getMessage()))

        handler = Capture()
        mod.logger.addHandler(handler)
        mod.logger.setLevel(logging.DEBUG)

        results = mod.scan_agent_group_dirs(
            [('local', root)],
            on_skip=lambda name, path, reason: skips.append((name, reason)),
        )
        mod.logger.removeHandler(handler)

        names = [n for n, _ in results]
        ok = True

        print(f'  返回包：{names}')
        if names != ['good-team']:
            print(f'  !! 期望只有 good-team，实际 {names}')
            ok = False

        bad = [s for s in skips if s[0] == 'bad-dir-name']
        print(f'  on_skip 记录：{len(skips)} 条')
        if not bad:
            print('  !! 名字对不上时 on_skip 没触发')
            ok = False
        else:
            print(f'  名字不符的回调：{bad[0][1][:70]}…')

        warns = [m for lv, m in records if lv >= logging.WARNING]
        if not any('bad-dir-name' in w for w in warns):
            print(f'  !! 名字不符没有 WARNING，实际 warning: {warns}')
            ok = False
        else:
            print(f'  WARNING：{len(warns)} 条（名字不符被提到 WARNING）')

        # 非 agent_group 目录不应产生 WARNING（否则日志会被刷屏）
        if any('not-a-group' in w for w in warns) or any('plain-folder' in w for w in warns):
            print('  !! 普通目录也报 WARNING 了，会刷屏')
            ok = False
        else:
            print('  普通目录：只 DEBUG，不刷屏')

        return ok
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_git_apply(orig: Path, patch: Path) -> bool:
    """在临时 git 仓库里真打一次补丁，证明维护方能直接 git apply。"""
    import subprocess

    tmp = Path(tempfile.mkdtemp(prefix='agpatch_'))
    try:
        repo = tmp / 'repo'
        target = repo / UPSTREAM_REL
        target.parent.mkdir(parents=True)
        shutil.copy2(orig, target)

        def run(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run(['git', *args], cwd=repo, capture_output=True,
                                  text=True, encoding='utf-8', errors='replace')

        if run('init', '-q', '.').returncode != 0:
            print('  跳过：本机没有 git 或初始化失败')
            return True  # 没有 git 不算补丁有问题
        run('add', '-A')
        run('-c', 'user.email=pr@local', '-c', 'user.name=pr', 'commit', '-qm', 'init')

        chk = run('apply', '--check', str(patch))
        if chk.returncode != 0:
            print('  !! git apply --check 失败（补丁打不上）')
            for line in (chk.stderr or '').strip().splitlines()[:4]:
                print('     ', line)
            return False
        print('  git apply --check：通过')

        app = run('apply', str(patch))
        if app.returncode != 0:
            print('  !! git apply 失败')
            return False

        # 打上之后内容必须跟我们的一致。比较前把 CRLF 归一成 LF：
        # Windows 上 git 默认 core.autocrlf=true，apply 会把 LF 写成 CRLF，
        # 那是 git 的换行策略，不是补丁内容有问题。
        applied = target.read_bytes().replace(b'\r\n', b'\n')
        ours = PATCHED.read_bytes().replace(b'\r\n', b'\n')
        if applied != ours:
            print('  !! 打上后的文件与改好版本内容不一致')
            return False
        print('  git apply：通过，打上后内容与改好版本一致（换行按 git 策略归一）')
        return True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    if not PATCHED.is_file():
        print(f'找不到改好的版本：{PATCHED}')
        return 2
    orig = find_upstream()
    print(f'上游原文件：{orig}')
    print(f'改好版本  ：{PATCHED}')

    print('\n[1] 生成 unified diff')
    patch = make_patch(orig, PATCHED)
    if not patch.strip():
        print('  两个文件没有差异')
        return 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / '0001-agent-group-skip-diagnostics.patch'
    # 必须显式 newline='\n'：Path.write_text 在 Windows 上会把 \n 转成 \r\n，
    # 补丁的上下文行变成 CRLF 后 git apply 一律打不上（踩过）。
    with open(out, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(patch)
    adds = sum(1 for l in patch.splitlines() if l.startswith('+') and not l.startswith('+++'))
    dels = sum(1 for l in patch.splitlines() if l.startswith('-') and not l.startswith('---'))
    print(f'  写入 {out.name}  +{adds} / -{dels} 行')

    print('\n[2] 编译改好的版本')
    check_compiles(PATCHED)

    print('\n[3] 行为验证')
    ok = behavior_test(PATCHED)

    print('\n[4] git apply 验证（在临时仓库里真打一次）')
    git_ok = check_git_apply(orig, out)

    print('\n' + '=' * 60)
    if not ok or not git_ok:
        print('RESULT: FAIL')
        return 1
    print('补丁已生成并验证：行为不变，跳过原因可见，普通目录不刷屏')
    print(f'补丁：{out}')
    print('RESULT: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
