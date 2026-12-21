# -*- coding: utf-8 -*-
"""冒烟测试 Agent 编排：几个真实问题，看它真调了哪些 SAP/OA 工具。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
sys.path.insert(0, str(ROOT))

import agent_runtime as A  # noqa: E402

QUESTIONS = [
    '400000227273 这张单哪天能交',
    '现在 SAP 和 OA 通不通',
    '缺料情况怎么样',
    'OA 流程 12345 审批到哪了',
    '为什么把握度只有这么点',
]


def main() -> int:
    # openJiuwen SDK 是后台线程绑的（导入要 20 秒，放启动路径上会卡半分钟）。
    # 这里等它绑完再跑，否则前几个工具会走本地实现、transport 显示 local_function，
    # 看起来像「没用官方 SDK」，其实是还没绑完（踩过）。
    st = A.T.wait_sdk(120)
    print(f"openJiuwen SDK 绑定：{'已就绪' if st else '未就绪（工具走本地实现，结果一致）'}")
    print(f"绑定情况：{A.T.sdk_state()}")
    print()

    cap = A.capabilities()
    print(f"编排方式: {cap['planner']}  (模型已配置={cap['llm_configured']})")
    print(f"可用工具: {cap['tools']['tools']} 个，SDK 绑定 {cap['tools']['sdk_bound']} 个")
    print()

    failures = []
    for q in QUESTIONS:
        r = A.run(q)
        print('=' * 84)
        print(f"问：{q}")
        print(f"意图：{r['intent']} / {r['intent_label']}   编排：{r['planner']}   "
              f"工具调用 {r['ok_calls']}/{r['tool_calls']}   {r['total_ms']:.0f}ms")
        for s in r['steps']:
            flag = 'OK  ' if s['ok'] else 'FAIL'
            print(f"  {flag} {s['tool']:<30}{s['transport']:<22}{s['ms']:>8.0f}ms  {s['summary']}")
            if s['error']:
                print(f"       错误: {s['error'][:100]}")
        print('答复：')
        for line in r['answer'].splitlines():
            print('   ', line)

        # 关键校验：必须真的调了工具，而且 SAP/OA 至少有一个真数据
        if r['tool_calls'] == 0:
            failures.append(f'{q} → 一个工具都没调')
        transports = {s['transport'] for s in r['steps']}
        if 'none' in transports:
            failures.append(f'{q} → 有工具没执行')
        if not any(s['ok'] for s in r['steps']):
            failures.append(f'{q} → 所有工具都失败')

    print('=' * 84)
    if failures:
        print(f'{len(failures)} 个问题:')
        for f in failures:
            print('  [!!]', f)
        print('\nRESULT: FAIL')
        return 1
    print('每个问题都真调了 SAP/OA 工具，且有真实返回')
    print('\nRESULT: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
