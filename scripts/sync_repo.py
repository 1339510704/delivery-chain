# -*- coding: utf-8 -*-
"""把当前代码目录同步进公开仓库（本地提交，不推送）。

背景：公开仓库最后提交停在 2026-12-03，代码结构还是旧的 `src/`，
而提交包写的是「不内嵌源码、代码见仓库地址」。评委打开仓库会看到 18 天前的旧版，
和 PPT / 文档 / 视频对不上。这个脚本负责把仓库对齐到当前代码。

安全约束：
- 不碰 `.git`，不推送，只做本地提交
- **绝不把真凭证提交**：`config/sap.json`、`config/oa.json` 里有真实密码，
  一律排除并写进 .gitignore
- 排除运行产物：`data/*.db`、`logs/`、`__pycache__`、`demo/demo_video.mp4`（52MB）、
  `demo/delivery-demo/node_modules`

用法：
    python scripts/sync_repo.py --repo <仓库路径> --dry-run   # 只看清单
    python scripts/sync_repo.py --repo <仓库路径>             # 真执行
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent

# 仓库里要保留的（不是代码产物）
PRESERVE = {'.git', 'LICENSE', 'AGENTS.md', 'DEVELOPMENT_LOG.md', '.gitignore'}

# 明确要删掉的旧结构
DELETE = ['src', '启动Demo.bat', 'start.sh']

# 旧结构遗留（源目录里已经没有对应文件）。显式列出，不用「源目录没有就删」
# 那种规则——那条规则会误删仓库自己的 LICENSE / AGENTS.md 之类。
CLEANUP_PREFIXES = [
    'demo/video_frames/',      # 160 张旧视频帧
    'demo/ppt_build/',         # 旧 slidep 格式 PPT 构建目录
    'demo/competition_raw/',   # 抓下来的赛事原始文本
    'agents/agents/',          # 旧版专家团位置（现在是 agents/delivery-chain/）
]
CLEANUP_EXACT = [
    'agents/SWARMSKILL.md',
    'demo/Demo脚本.md',
    'demo/答辩与演示执行手册.md',
    'demo/权重标定实验.py',
    'demo/record_video.py',
    'demo/download_sample.py',
    'demo/fetch_attachment.py',
    'demo/fetch_attachment2.py',
    'demo/fetch_comp.py',
    'demo/video_run.log',
    # 旧截图（新截图是 01_overview.png…11_dispatch_date.png，已随源目录复制进来）
    'demo/shots/dash.png',
    'demo/shots/eco.png',
    'demo/shots/eco_probe.png',
    'demo/shots/hots_decided.png',
    'demo/shots/integration_push.png',
    'demo/shots/orders.png',
    'demo/shots/promise.png',
    'demo/shots/rsi.png',
    'demo/shots/schedule.png',
    'docs/技术方案.md',          # 12-01 版，说 8 视图，与现在 11 视图冲突
    'docs/外部系统对接指南.md',   # 12-01 版，描述旧 integrations 结构
    'integrations/README.md',
    'integrations/sap_adapter.py',
    'integrations/sap_mock.py',
    'integrations/sap_mock_store.json',
    'tests/test_suite.py',
    'scripts/scrub_public.py',   # 规则表里有真值，不进公开仓库
]

# 要同步的目录
COPY_DIRS = ['app', 'engine', 'web', 'connectors', 'tests', 'scripts', 'agents',
             'docs', 'ecosystem', 'presentation', 'integrations', 'config', 'demo',
             'data']   # data 只带 .csv 种子（rel_ok 里过滤），运行库不进

# 要同步的根文件
COPY_FILES = ['business_closure.py', 'event_watcher.py', 'production_pipeline.py',
              'rsi.py', 'sap_pipeline.py', 'task_engine.py',
              'README.md', 'CHANGELOG.md', 'VERSION.txt', 'LICENSES.md',
              'THIRD_PARTY_NOTICES.md', 'requirements.txt', 'Dockerfile',
              'docker-compose.yml', 'run_windows.bat', 'run_mac_linux.sh']

# 任何路径命中就跳过
EXCLUDE_PARTS = {'__pycache__', 'node_modules', '.pytest_cache', '.git',
                 '.hyperframes', 'renders'}
EXCLUDE_SUFFIX = {'.pyc', '.pyo'}
# 真凭证 / 运行产物 / 超大文件
EXCLUDE_REL = {
    'config/sap.json',
    'config/oa.json',
    'demo/demo_video.mp4',
    # 渲染中间产物、旧版视频备份：体积大且随时可重生成
    'demo/delivery-demo/renders',
    'demo/delivery-demo/.hyperframes',
    # 脱敏工具本身含真实主机/账号的替换规则，进公开仓库等于又泄露一遍
    'scripts/scrub_public.py',
}

GITIGNORE_ADD = """
# --- 2026-12-21 同步时补：凭证与运行产物不入库 ---
config/sap.json
config/oa.json
config/model.json
config/feishu.json
# 只忽略运行库和报告，data/*.csv 是排程种子，必须进仓库
data/*.db
data/reports/
logs/
demo/demo_video.mp4
demo/delivery-demo/node_modules/
demo/delivery-demo/.hyperframes/
demo/delivery-demo/renders/
demo/_backup_*.mp4
_archive/
"""


def rel_ok(rel: str) -> bool:
    """这个相对路径能不能进仓库。"""
    if rel in EXCLUDE_REL:
        return False
    # 目录前缀（备份视频、渲染产物）也不进
    r = rel.replace('\\', '/')
    if r.startswith('demo/delivery-demo/renders/') or r.startswith('demo/delivery-demo/.hyperframes/'):
        return False
    if '/_backup_' in r or r.startswith('_archive/'):
        return False
    parts = rel.replace('\\', '/').split('/')
    if any(p in EXCLUDE_PARTS for p in parts):
        return False
    if Path(rel).suffix in EXCLUDE_SUFFIX:
        return False
    # logs/ 全是运行产物
    if parts[0] == 'logs':
        return False
    # data/ 里两种东西：排程用的种子 CSV（必须进仓库，不然跑不起来）
    # 和 SQLite 运行库 / 压测报告（不进）。按扩展名区分。
    if parts[0] == 'data':
        return Path(rel).suffix.lower() == '.csv'
    return True


def plan(repo: Path) -> tuple[list[Path], list[tuple[Path, Path]], list[Path], list[Path]]:
    """返回 (要删的旧结构, 要复制的(源,目标), 要跳过的, 要清理的旧遗留文件)。"""
    deletes = [repo / d for d in DELETE if (repo / d).exists()]

    # 旧遗留：按显式清单和前缀收集（只收仓库里真实存在的）
    stale: list[Path] = []
    for rel in CLEANUP_EXACT:
        p = repo / rel
        if p.is_file():
            stale.append(p)
    for prefix in CLEANUP_PREFIXES:
        base = repo / prefix
        if base.is_dir():
            stale.extend(sorted(f for f in base.rglob('*') if f.is_file()))

    copies: list[tuple[Path, Path]] = []
    skipped: list[Path] = []

    for d in COPY_DIRS:
        base = SRC / d
        if not base.is_dir():
            continue
        for f in base.rglob('*'):
            if not f.is_file():
                continue
            rel = f.relative_to(SRC).as_posix()
            if not rel_ok(rel):
                skipped.append(f)
                continue
            copies.append((f, repo / rel))

    for name in COPY_FILES:
        f = SRC / name
        if not f.is_file():
            continue
        rel = name
        if not rel_ok(rel):
            skipped.append(f)
            continue
        copies.append((f, repo / rel))

    return deletes, copies, skipped, stale


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(['git', *args], cwd=repo, capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    if check and r.returncode != 0:
        raise SystemExit(f'git {" ".join(args)} 失败：{(r.stderr or r.stdout)[:400]}')
    return r


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', required=True)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--no-commit', action='store_true', help='只改文件不提交')
    a = ap.parse_args()

    repo = Path(a.repo).resolve()
    if not (repo / '.git').exists():
        raise SystemExit(f'{repo} 不是 git 仓库')
    if not (repo / 'README.md').exists():
        raise SystemExit(f'{repo} 看起来不是目标仓库')

    deletes, copies, skipped, stale = plan(repo)

    print(f'源：{SRC}')
    print(f'目标仓库：{repo}')
    print(f'\n[删除] {len(deletes)} 项（旧结构）')
    for d in deletes:
        print(f'  - {d.relative_to(repo).as_posix()}')

    print(f'\n[清理] {len(stale)} 个旧遗留文件')
    by_area: dict[str, int] = {}
    for f in stale:
        area = f.relative_to(repo).as_posix().split('/')[0]
        by_area[area] = by_area.get(area, 0) + 1
    for k in sorted(by_area):
        print(f'  - {k}/ 下 {by_area[k]} 个')

    print(f'\n[复制] {len(copies)} 个文件')
    by_top: dict[str, int] = {}
    for src, _ in copies:
        top = src.relative_to(SRC).as_posix().split('/')[0]
        by_top[top] = by_top.get(top, 0) + 1
    for k in sorted(by_top):
        print(f'  + {k:<20} {by_top[k]:>4} 个')

    print(f'\n[排除] {len(skipped)} 个（凭证/产物/大文件/缓存）')
    for f in skipped[:12]:
        print(f'  x {f.relative_to(SRC).as_posix()}')
    if len(skipped) > 12:
        print(f'  … 另有 {len(skipped)-12} 个')

    # 硬检查：凭证绝不能出现
    leak = [s for s, _ in copies if s.relative_to(SRC).as_posix() in EXCLUDE_REL]
    if leak:
        print('\n[!!] 凭证文件混进复制清单了，停止')
        for s in leak:
            print('   ', s)
        return 1

    if a.dry_run:
        print('\n干跑结束，没有改动任何文件。')
        return 0

    print('\n[执行]')
    for d in deletes:
        if d.is_dir():
            shutil.rmtree(d)
        else:
            d.unlink()
        print(f'  删除 {d.relative_to(repo).as_posix()}')

    for f in stale:
        f.unlink(missing_ok=True)
    # 清掉清空后的空目录
    for prefix in CLEANUP_PREFIXES:
        base = repo / prefix.rstrip('/')
        if base.is_dir() and not any(base.iterdir()):
            base.rmdir()
    print(f'  清理 {len(stale)} 个旧遗留文件')

    for src, dst in copies:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    print(f'  复制 {len(copies)} 个文件')

    gi = repo / '.gitignore'
    text = gi.read_text(encoding='utf-8') if gi.is_file() else ''
    if 'config/sap.json' not in text:
        gi.write_text(text.rstrip() + '\n' + GITIGNORE_ADD, encoding='utf-8')
        print('  更新 .gitignore（补凭证与产物规则）')

    print('\n[git]')
    git(repo, 'add', '-A')

    # 提交前再查一次暂存区里有没有凭证
    # 注意要看 name-status：这些文件**从仓库删掉**是好事（脱敏工具、旧凭证），
    # 只有新增/修改才算泄露。原来只看 name-only，会把删除也拦下（踩过）。
    staged_status = git(repo, 'diff', '--cached', '--name-status').stdout.splitlines()
    staged = [ln.split('\t')[-1] for ln in staged_status if ln.strip()]
    bad = [ln.split('\t')[-1] for ln in staged_status
           if ln[:1] in ('A', 'M') and (
               ln.split('\t')[-1] in EXCLUDE_REL
               or 'sap.json' in ln.split('\t')[-1]
               or 'oa.json' in ln.split('\t')[-1])]
    if bad:
        print('[!!] 暂存区里有凭证文件，回滚：')
        for b in bad:
            print('   ', b)
        git(repo, 'reset')
        return 1

    print(f'  暂存 {len(staged)} 个文件，未发现凭证')

    if a.no_commit:
        print('\n已暂存，未提交（--no-commit）')
        return 0

    msg = ('同步到 2026-12-21 代码：Agent 调度层 + OA 接入 + 长期任务/主动事件/执行闭环\n'
           '\n'
           '- 结构从 src/ 迁到 app/ + engine/ + 根模块\n'
           '- 新增 app/tool_registry.py（10 个 openJiuwen ToolCard）、app/agent_runtime.py（编排层）\n'
           '- 新增 connectors/oa_e9.py（泛微 E9 WorkflowService SOAP）\n'
           '- 新增 task_engine.py / event_watcher.py / business_closure.py\n'
           '- 前端 8 视图 → 11 视图，加地址栏路由\n'
           '- 测试 128 项（旧口径）→ 79 个用例\n'
           '- 文档全面对齐；凭证与运行产物不入库')
    r = git(repo, '-c', 'user.name=delivery-chain', '-c', 'user.email=dev@local',
            'commit', '-m', msg, check=False)
    if r.returncode != 0:
        print(f'  提交失败：{(r.stdout + r.stderr)[:300]}')
        return 1
    print('  提交完成')
    print()
    print(git(repo, 'log', '--oneline', '-2').stdout)
    print(git(repo, 'status', '--short').stdout or '  工作区干净')
    return 0


if __name__ == '__main__':
    sys.exit(main())
