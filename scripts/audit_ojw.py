# -*- coding: utf-8 -*-
"""核实 openJiuwen 各组件到底是不是真的 real_sdk。

起因：LocalFunction 构造时 import openjiuwen.core.runner，而它依赖 pymilvus（本机没装），
所以 _TOOLS 可能一直是 None、一直被当成 local_fallback。
这里逐项打印真实状态，不猜。
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
sys.path.insert(0, str(ROOT))

import ojw_bridge as b  # noqa: E402


def main() -> int:
    print('HAS_CORE  =', getattr(b, 'HAS_CORE', None))
    print('HAS_SWARM =', getattr(b, 'HAS_SWARM', None))
    tools = getattr(b, '_TOOLS', None)
    print('_TOOLS    =', 'None（LocalFunction 没建起来）' if tools is None else f'{len(tools)} 个')
    print()

    print('=== 各组件真实状态 ===')
    print(f"{'组件':<24}{'模式':<16}{'说明'}")
    print('-' * 88)
    real = 0
    for c in b.catalog():
        mode = c.get('mode', '')
        if mode == 'real_sdk':
            real += 1
        detail = (c.get('detail') or c.get('purpose') or '')[:56]
        print(f"{c['name']:<24}{mode:<16}{detail}")
    print('-' * 88)
    print(f'real_sdk {real}/{len(b.catalog())}')

    print('\n=== 真跑一次工具调用，看 transport ===')
    r = b.call_tool('check_window', {'order_id': '20261100187'})
    print('返回:', json.dumps(r, ensure_ascii=False)[:200])
    logs = b.call_log(3)
    for lg in logs[:3]:
        print(f"  {lg.get('component','')}: {lg.get('mode','')} / {lg.get('operation','')[:40]}")

    print('\n=== 结论 ===')
    if tools is None:
        print('  LocalFunction 建不起来 → agent-core 实际是 local_fallback，')
        print('  但 catalog 里标的是 real_sdk，这是**虚报**，必须修。')
        return 1
    print('  LocalFunction 可用')
    return 0


if __name__ == '__main__':
    sys.exit(main())
