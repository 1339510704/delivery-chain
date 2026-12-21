# -*- coding: utf-8 -*-
"""冒烟测试工具注册表：每个工具真调一次，看真实/降级与耗时。"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
sys.path.insert(0, str(ROOT))

import tool_registry as T  # noqa: E402

CASES = [
    ('sap_check_connection', {}),
    ('sap_query_production_orders', {'limit': 3}),
    ('sap_query_planned_orders', {'limit': 3}),
    ('sap_query_net_requirements', {'limit': 3}),
    ('sap_run_schedule', {'iters': 120}),
    ('engine_explain_confidence', {'iters': 120}),
    ('oa_check_connection', {}),
    ('oa_get_user_id', {}),
    ('oa_get_workflow', {'requestid': 1}),
    ('oa_build_approval_draft', {'requestid': 1, 'remark': '冒烟测试'}),
    ('not_a_real_tool', {}),
]


def brief(name, res):
    if not isinstance(res, dict):
        return ''
    if name.startswith('sap_query'):
        rows = res.get('rows') or []
        first = rows[0].get('order_no') or rows[0].get('material_no') or '' if rows else ''
        return f"count={res.get('count')} 首条={first}"
    if name == 'sap_check_connection':
        return f"ok={res.get('ok')} mode={res.get('mode')}"
    if name == 'sap_run_schedule':
        pr = ((res.get('result') or {}).get('promise') or {})
        return (f"order={res.get('order_no')} 三档={pr.get('earliest')}/{pr.get('likely')}/"
                f"{pr.get('latest')} 把握度={pr.get('confidence')}")
    if name == 'engine_explain_confidence':
        return f"把握度={res.get('confidence')}"
    if name == 'oa_check_connection':
        return f"ok={res.get('ok')} userid={res.get('userid')}"
    if name == 'oa_get_user_id':
        return f"userid={res.get('userid')}"
    if name == 'oa_get_workflow':
        wf = res.get('workflow') or {}
        return f"标题={wf.get('requestName','')} 节点={wf.get('currentNodeName','')}"
    if name == 'oa_build_approval_draft':
        d = res.get('draft') or {}
        return f"可执行={d.get('executable')} 动作={d.get('action')}"
    return res.get('error', '')[:60]


def main():
    st = T.stats()
    print(f"工具 {st['tools']} 个，SDK 绑定 {st['sdk_bound']} 个，SDK 可用={st['sdk_ok']}")
    print(f"分类: {st['by_kind']}\n")
    print(f"{'工具':<32}{'结果':<6}{'模式':<10}{'通道':<22}{'耗时':>9}  摘要")
    print('-' * 108)

    failures = []
    for name, args in CASES:
        r = T.invoke(name, args)
        res = r.get('result') or {}
        print(f"{name:<32}{'OK' if r['ok'] else 'FAIL':<6}"
              f"{str(r.get('mode') or '-'):<10}{r['transport']:<22}{r['ms']:>8}ms  {brief(name, res)}")
        if r.get('error'):
            print(f"    → {r['error'][:110]}")
        # 故意传一个不存在的工具，必须被拦住
        if name == 'not_a_real_tool':
            if r['ok']:
                failures.append('不存在的工具居然返回成功')
        elif name != 'oa_get_workflow' and not r['ok']:
            failures.append(f'{name} 调用失败: {r.get("error") or res.get("error")}')

    print('-' * 108)
    print(f"调用日志 {len(T.call_log())} 条")
    if failures:
        print(f"\n{len(failures)} 个问题:")
        for f in failures:
            print('  [!!]', f)
        return 1
    print('\nRESULT: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
