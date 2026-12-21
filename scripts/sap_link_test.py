#!/usr/bin/env python3
"""SAP 300 测试机联调自检（只读、不会改 SAP 任何数据）。

用法：
  python scripts/sap_link_test.py            # 用 config/sap.json 或环境变量
  python scripts/sap_link_test.py --verbose  # 打印连接目标（脱敏，不含密码）
  python scripts/sap_link_test.py --table mara --where "mtart='WG02'"  # 顺带查一张表

退出码：0=连通且认证通过；1=网络不可达；2=认证/权限失败；3=配置缺失。
"""
import sys, argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from connectors.sap_adt import SapAdtConnector, load_config  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--table', default='')
    ap.add_argument('--where', default='')
    ap.add_argument('--rows', type=int, default=5)
    args = ap.parse_args()

    cfg = load_config()
    if not cfg.get('ashost'):
        print('[配置缺失] 未找到 SAP ashost。复制 config/sap.example.json 为 sap.json，'
              '或设置 SAP_ASHOST/SAP_CLIENT/SAP_USER/SAP_PASSWORD。')
        return 3

    if args.verbose:
        print(f"目标: {cfg.get('ashost')}:{cfg.get('port') or 8000} client={cfg.get('client')} "
              f"user={cfg.get('user')} ssl={cfg.get('ssl','no')}")

    c = SapAdtConnector(config=cfg)
    r = c.test()
    mode = r.get('mode')
    detail = r.get('warnings') or []
    msg = ' '.join(str(x) for x in detail)

    if r.get('ok'):
        print('[连通] SAP 300 测试机认证通过（sapcli 读 T000 成功）。')
    elif 'Unauthorized' in msg or '401' in msg or '403' in msg:
        print(f'[认证/权限失败] {msg}')
        return 2
    elif 'timed out' in msg.lower() or 'unreachable' in msg.lower() or 'refused' in msg.lower() or '连接 SAP 失败' in msg:
        print(f'[网络不可达] {msg}')
        print('提示：300 测试机在内网 172.31.26.x，需先连上 CorpLink/飞连 VPN。')
        return 1
    else:
        print(f'[未连通] mode={mode} {msg}')
        return 1

    if args.table:
        q = c.query_table(args.table, args.where, args.rows)
        print(f"[查表 {args.table}] ok={q.get('ok')} mode={q.get('mode')}")
        if q.get('data'):
            print(str(q['data'])[:1000])
        if q.get('warnings'):
            print('警告:', q['warnings'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
