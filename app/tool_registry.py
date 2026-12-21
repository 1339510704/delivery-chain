# -*- coding: utf-8 -*-
"""Agent 工具注册表：把 SAP 和 OA 的真实操作封装成可被 Agent 调用的工具。

为什么要这一层（这是本次架构改动的核心）：
    之前 SAP/OA 是 server.py 里直接 import 模块拿数据，Agent 只是个壳，
    工具返回的是写死的假数据（confidence=0.85 这种）。换系统就得改代码，
    没有任何通用性。

    现在统一成「工具」：
      - 每个能力是一个 ToolCard，带 JSON Schema 参数定义
      - Agent 通过 invoke() 调用，不知道底下是 SAP 还是 OA
      - 换系统只换连接器，工具签名不变
      - 每次调用都留痕（谁调、多久、真还是降级），可审计

工具分三类：
    sap     —— 生产订单 / 计划订单 / 净需求 / 排产（只读 + 本地计算）
    oa      —— 流程详情 / 人员识别 / 审批草稿（只读 + 生成草稿）
    engine  —— 本地引擎（排程、承诺单）

真实优先、可降级、不虚报：每个工具返回里都带 mode=real|degraded。
"""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# openJiuwen 必须用项目自带的依赖目录（跟 ojw_bridge 一致）。
# site-packages 里那份 openjiuwen 缺 pymilvus，LocalFunction 构造时会
# import openjiuwen.core.runner → context_engine → session → checkpointer → pymilvus，
# 直接 ModuleNotFoundError，工具就绑不上 SDK 了。这是实测踩过的坑。
_DEPS_ROOT = Path(os.environ.get('OJW_DEPS', r'E:\Desktop\Ai\_openjiuwen_deps'))
for _pkg in ('openjiuwen', 'workswarm', '_shared'):
    _d = _DEPS_ROOT / 'pkgs' / _pkg
    if _d.is_dir() and str(_d) not in sys.path:
        sys.path.insert(0, str(_d))


@dataclass
class ToolSpec:
    name: str
    kind: str                       # sap | oa | engine
    title: str
    description: str
    params: dict[str, Any]          # JSON Schema properties
    required: list[str]
    func: Callable[..., Any]
    readonly: bool = True
    requires: str = ''              # '' | 'sap' | 'oa'：调用前检查该连接是否就绪
    tags: list[str] = field(default_factory=list)


TOOLS: dict[str, ToolSpec] = {}


def register(spec: ToolSpec) -> ToolSpec:
    TOOLS[spec.name] = spec
    return spec


# --------------------------------------------------------------------------
# SAP 工具（真实读 300 测试机）
# --------------------------------------------------------------------------
def _sap_conn():
    from connectors.sap_adt import load_config
    return load_config()


def sap_check_connection() -> dict:
    from connectors.sap_adt import SapAdtConnector
    return SapAdtConnector().test()


def sap_query_production_orders(limit: int = 10) -> dict:
    import production_pipeline as PP
    rows = PP.fetch_production_orders(int(limit))
    return {'mode': 'real' if rows else 'degraded', 'count': len(rows), 'rows': rows,
            'table': 'AFKO + AFPO', 'system': 'SAP 300 测试机'}


def sap_query_planned_orders(limit: int = 10) -> dict:
    import production_pipeline as PP
    rows = PP.fetch_planned_orders(int(limit))
    return {'mode': 'real' if rows else 'degraded', 'count': len(rows), 'rows': rows,
            'table': 'PLAF', 'system': 'SAP 300 测试机'}


def sap_query_net_requirements(limit: int = 10) -> dict:
    import production_pipeline as PP
    rows = PP.fetch_net_requirements(int(limit))
    return {'mode': 'real' if rows else 'degraded', 'count': len(rows), 'rows': rows,
            'table': 'MDRS', 'system': 'SAP 300 测试机'}


def sap_run_schedule(order_no: str = '', iters: int = 300) -> dict:
    """对一张 SAP 生产订单跑真排程，出三档交期。order_no 空则取第一张。"""
    import production_pipeline as PP
    rows = PP.fetch_production_orders(10)
    if not rows:
        return {'mode': 'degraded', 'error': 'SAP 没返回生产订单，无法排程'}
    target = None
    if order_no:
        target = next((r for r in rows if str(r.get('order_no')) == str(order_no)), None)
        if target is None:
            return {'mode': 'degraded', 'error': f'订单 {order_no} 不在前 10 条生产订单里',
                    'available': [r.get('order_no') for r in rows]}
    else:
        target = rows[0]
    res = PP.schedule_production(target, iters=int(iters))
    return {'mode': 'real', 'order_no': target.get('order_no'),
            'material': target.get('material_no'), 'qty': target.get('qty'),
            'result': res}


# --------------------------------------------------------------------------
# OA 工具（真实读 oa-test.example.internal:8088 测试机）
# --------------------------------------------------------------------------
def _oa():
    from connectors.oa_e9 import OaE9Connector
    return OaE9Connector()


def oa_check_connection() -> dict:
    return _oa().test()


def oa_get_user_id(loginid: str = '') -> dict:
    c = _oa()
    uid = c.get_user_id(loginid or None)
    return {'mode': 'real' if uid else 'degraded', 'loginid': loginid or c.loginid,
            'userid': uid, 'system': c.base}


def oa_get_workflow(requestid: int = 0) -> dict:
    c = _oa()
    if not requestid:
        return {'mode': 'degraded', 'error': '缺少 requestid'}
    wf = c.get_workflow(int(requestid))
    if not wf:
        return {'mode': 'degraded', 'error': f'流程 {requestid} 查不到（不存在或无权限）'}
    return {'mode': 'real', 'workflow': wf}


def oa_build_approval_draft(requestid: int = 0, remark: str = '', action: str = 'submit') -> dict:
    c = _oa()
    if not requestid:
        return {'mode': 'degraded', 'error': '缺少 requestid'}
    return {'mode': 'real', 'draft': c.build_approval_draft(int(requestid), remark, action)}


# --------------------------------------------------------------------------
# 引擎工具（本地确定性计算）
# --------------------------------------------------------------------------
def sap_configured() -> bool:
    """SAP 是否配了连接信息。没配就让 Agent 走本地演示订单，
    否则评委机器上点什么都只会看到「未配置 SAP ashost」。"""
    try:
        from connectors.sap_adt import load_config
        c = load_config()
        return bool(c.get('ashost') and c.get('user'))
    except Exception:
        return False


def oa_configured() -> bool:
    try:
        from connectors.oa_e9 import load_config as oa_load
        c = oa_load()
        return bool(c.get('baseUrl'))
    except Exception:
        return False


def local_query_demo_orders(limit: int = 10) -> dict:
    """读仓库自带的演示订单（data/orders.csv），不需要 SAP。

    给没有 SAP 权限的人用：订单数据是仓库里的演示数据，
    但排程算法、三档交期、把握度都是真的。
    """
    from engine import model as M
    data = ROOT / 'data'
    try:
        orders = M.load_orders(str(data / 'orders.csv'))
    except Exception as exc:
        return {'mode': 'error', 'error': f'读不到 data/orders.csv：{exc}'}
    rows = [{'order_no': o.id, 'customer': o.customer, 'product': o.product,
             'qty': o.qty, 'due_date': o.due.isoformat() if o.due else '',
             'status': o.status} for o in orders[:int(limit)]]
    return {'mode': 'local_demo', 'count': len(rows), 'rows': rows,
            'table': 'data/orders.csv（仓库自带演示订单，非 SAP 真表）',
            'system': '本地演示数据'}


def local_run_schedule(order_id: str = '', iters: int = 300) -> dict:
    """用演示订单跑真排程：工序级有限产能 + 模拟退火，出三档交期。

    和 sap_run_schedule 用的是同一套 engine/，区别只是订单来自 CSV 而不是 SAP 真表。
    返回里 mode=local_demo，明确区分于 SAP 真数据。
    """
    from datetime import date
    from engine import model as M, rough, fine, optimizer, promise

    data = ROOT / 'data'
    try:
        orders = M.load_orders(str(data / 'orders.csv'))
        resources = M.load_resources(str(data / 'resources.csv'))
        routing = M.load_routing(str(data / 'routing.csv'))
    except Exception as exc:
        return {'mode': 'error', 'error': f'读不到演示数据：{exc}'}
    if not orders:
        return {'mode': 'error', 'error': '演示订单为空（data/orders.csv）'}

    week_start = date(2026, 11, 16)   # 演示基准周，跟 SAP 路径一致
    target = None
    if order_id:
        target = next((o for o in orders if str(o.id) == str(order_id)), None)
    if target is None:
        target = orders[0]

    ops = M.build_ops(orders, routing)
    window, ratios = rough.feasible_window(target, orders, ops, resources, week_start)
    opt = optimizer.optimize(orders, ops, resources, week_start,
                             horizon_days=10, iters=int(iters), routing=routing)

    entries = []
    for rec in opt.get('schedule', opt.get('entries', [])):
        if str(rec.get('order_id')) == target.id:
            entries.append(M.ScheduleEntry(
                order_id=target.id, resource=rec.get('resource', ''),
                start=rec.get('start'), end=rec.get('end')))
    if not entries:
        entries, _ = fine.schedule_bottlenecks(orders, ops, resources, week_start)
        entries = [e for e in entries if e.order_id == target.id]
    if not entries:
        return {'mode': 'error', 'error': f'订单 {target.id} 没排上，无法答复'}

    card = promise.build_promise(target, entries, ops, week_start)
    return {
        'mode': 'local_demo',
        'source': 'data/orders.csv（仓库自带演示订单，非 SAP 真表）',
        'order_no': target.id,
        'customer': target.customer,
        'material': target.product,
        'qty': target.qty,
        'result': {'promise': card.to_dict(),
                   'feasible_window': window.isoformat() if window else None,
                   'load_ratios': {k: round(v, 3) for k, v in ratios.items()},
                   'algorithm': '工序级有限产能 + 模拟退火（engine/optimizer.py，真算法）',
                   'iters': int(iters)},
    }


def engine_explain_confidence(order_no: str = '', iters: int = 300) -> dict:
    """把把握度拆开：每一项扣了多少，为什么。"""
    # 没配 SAP 就用演示订单算，保证评委机器上也能看到拆解
    r = sap_run_schedule(order_no, iters) if sap_configured() else local_run_schedule(order_no, iters)
    if r.get('mode') not in ('real', 'local_demo'):
        return r
    card = (r.get('result') or {}).get('promise') or {}
    return {'mode': r.get('mode'), 'order_no': r.get('order_no'),
            'earliest': card.get('earliest'), 'likely': card.get('likely'),
            'latest': card.get('latest'), 'confidence': card.get('confidence'),
            'breakdown': card.get('confidence_breakdown') or card.get('factors') or {},
            'reasons': card.get('reasons') or []}


def engine_insert_scenarios(qty: int = 10000, due: str = '', print_type: str = 'water',
                            flute: str = 'B', material: str = '120+120+120',
                            ups: int = 2, unfold_mm: int = 800,
                            material_eta: str = '', priority: int = 9) -> dict:
    """插单三方案：真跑三次排程算代价，再用 Pareto 支配挑出该摆给用户的选项。

    以前三个方案的代价是写死的文字，这个工具把它算出来：
    A 保交期 / B 降级排队 / C 拒单，各给「推迟天数 + 成本」两个目标，
    被支配的方案剔掉，只留 Pareto 前沿。
    """
    from datetime import timedelta
    from engine import model as M
    from engine.scenarios import evaluate

    data = ROOT / 'data'
    try:
        orders = M.load_orders(str(data / 'orders.csv'))
        resources = M.load_resources(str(data / 'resources.csv'))
        routing = M.load_routing(str(data / 'routing.csv'))
    except Exception as exc:
        return {'mode': 'error', 'error': f'读不到演示数据：{exc}'}
    if not orders:
        return {'mode': 'error', 'error': '演示订单为空（data/orders.csv）'}
    if not due:
        due = (M.WEEK_START + timedelta(days=4)).isoformat()
    req = {'id': 'INSERT-TOOL', 'qty': int(qty), 'due': due,
           'print_type': print_type, 'flute': flute, 'material': material,
           'ups': int(ups), 'unfold_mm': int(unfold_mm),
           'material_eta': material_eta or None, 'priority': int(priority)}
    r = evaluate(orders, resources, routing, M.WEEK_START, req)
    r['mode'] = 'local_demo'
    r['source'] = 'data/orders.csv（仓库自带演示订单，非 SAP 真表）'
    return r


def engine_explain_redline(mean_service_min: float = 120.0) -> dict:
    """解释 85% 负荷红线是怎么算出来的：Kingman 公式（VUT 方程）。"""
    from engine.theory import justify_red_line, red_line_table
    j = justify_red_line(mean_service_min=float(mean_service_min))
    j['table'] = red_line_table(mean_service_min=float(mean_service_min))
    j['mode'] = 'local'
    return j


# --------------------------------------------------------------------------
# 注册表
# --------------------------------------------------------------------------
register(ToolSpec(
    'sap_check_connection', 'sap', 'SAP 连通自检',
    '检查 SAP 300 测试机是否可达、账号是否有效。不读业务数据。',
    {}, [], sap_check_connection, readonly=True, requires='sap', tags=['诊断']))

register(ToolSpec(
    'sap_query_production_orders', 'sap', '查生产订单',
    '从 SAP 生产订单表（AFKO/AFPO）读真实生产订单：订单号、物料、数量、计划开始/完工。',
    {'limit': {'type': 'integer', 'description': '最多返回几条，默认 10'}},
    [], sap_query_production_orders, readonly=True, requires='sap', tags=['取数']))

register(ToolSpec(
    'sap_query_planned_orders', 'sap', '查计划订单',
    '从 SAP 计划订单表（PLAF）读真实计划订单。',
    {'limit': {'type': 'integer', 'description': '最多返回几条，默认 10'}},
    [], sap_query_planned_orders, readonly=True, requires='sap', tags=['取数']))

register(ToolSpec(
    'sap_query_net_requirements', 'sap', '查净需求',
    '从 SAP 净需求表（MDRS）读真实净需求。',
    {'limit': {'type': 'integer', 'description': '最多返回几条，默认 10'}},
    [], sap_query_net_requirements, readonly=True, requires='sap', tags=['取数']))

register(ToolSpec(
    'sap_run_schedule', 'sap', '跑真排程',
    '对一张 SAP 生产订单跑工序级有限产能 + 模拟退火，产出三档交期与把握度。'
    '不传订单号则取第一张。',
    {'order_no': {'type': 'string', 'description': 'SAP 生产订单号，可留空'},
     'iters': {'type': 'integer', 'description': '退火迭代次数，默认 300'}},
    [], sap_run_schedule, readonly=True, requires='sap', tags=['排程']))

register(ToolSpec(
    'oa_check_connection', 'oa', 'OA 连通自检',
    '检查泛微 OA 测试机是否可达、账号是否有效。',
    {}, [], oa_check_connection, readonly=True, requires='oa', tags=['诊断']))

register(ToolSpec(
    'oa_get_user_id', 'oa', 'OA 账号转用户ID',
    '把 OA 登录账号转成 userid。查流程详情前要先拿到 userid。',
    {'loginid': {'type': 'string', 'description': 'OA 登录账号，可留空用配置里的'}},
    [], oa_get_user_id, readonly=True, requires='oa', tags=['取数']))

register(ToolSpec(
    'oa_get_workflow', 'oa', '查 OA 流程详情',
    '查单条 OA 流程：标题、发起人、当前节点、状态、表单字段、流转日志。',
    {'requestid': {'type': 'integer', 'description': 'OA 流程号 requestid'}},
    ['requestid'], oa_get_workflow, readonly=True, requires='oa', tags=['取数']))

register(ToolSpec(
    'oa_build_approval_draft', 'oa', '生成 OA 审批草稿',
    '生成一条 OA 审批草稿（不提交）。真提交要人工在 OA 确认。',
    {'requestid': {'type': 'integer', 'description': 'OA 流程号'},
     'remark': {'type': 'string', 'description': '审批意见'},
     'action': {'type': 'string', 'description': 'submit 或 reject'}},
    ['requestid'], oa_build_approval_draft, readonly=False, requires='oa', tags=['执行']))

register(ToolSpec(
    'local_query_demo_orders', 'engine', '查演示订单',
    '读仓库自带的演示订单（data/orders.csv），不需要 SAP 权限。'
    '排程算法是真的，只是订单数据是演示数据。',
    {'limit': {'type': 'integer', 'description': '最多返回几条，默认 10'}},
    [], local_query_demo_orders, readonly=True, tags=['取数', '无SAP可用']))

register(ToolSpec(
    'local_run_schedule', 'engine', '跑演示排程',
    '用仓库自带演示订单跑真排程（工序级有限产能 + 模拟退火），出三档交期与把握度。'
    '不需要 SAP 权限；返回 mode=local_demo 以示区分。',
    {'order_id': {'type': 'string', 'description': '演示订单号，可留空取第一条'},
     'iters': {'type': 'integer', 'description': '退火迭代次数，默认 300'}},
    [], local_run_schedule, readonly=True, tags=['排程', '无SAP可用']))

register(ToolSpec(
    'engine_explain_confidence', 'engine', '拆解把握度',
    '把某张订单的把握度逐项拆开：每项扣多少、为什么扣。用于对客户解释。',
    {'order_no': {'type': 'string', 'description': 'SAP 生产订单号，可留空'},
     'iters': {'type': 'integer', 'description': '退火迭代次数，默认 300'}},
    [], engine_explain_confidence, readonly=True, tags=['解释']))

register(ToolSpec(
    'engine_insert_scenarios', 'engine', '插单三方案代价',
    '把一张插单按「保交期 / 降级排队 / 拒单」各排一遍，真算出推迟天数和额外成本，'
    '再用 Pareto 支配剔掉明显更差的方案，只留前沿上的选项。',
    {'qty': {'type': 'integer', 'description': '插单数量（只），默认 10000'},
     'due': {'type': 'string', 'description': '要求交付日 YYYY-MM-DD，留空取本周内'},
     'print_type': {'type': 'string', 'description': '印刷方式 water / offset，默认 water'},
     'flute': {'type': 'string', 'description': '楞型，默认 B'},
     'material': {'type': 'string', 'description': '原纸组合，默认 120+120+120'},
     'ups': {'type': 'integer', 'description': '拼版数，默认 2'},
     'unfold_mm': {'type': 'integer', 'description': '展开尺寸 mm，默认 800'},
     'material_eta': {'type': 'string', 'description': '原纸到货日 YYYY-MM-DD，可留空'},
     'priority': {'type': 'integer', 'description': '优先级，默认 9'}},
    [], engine_insert_scenarios, readonly=True, tags=['排程', '决策']))

register(ToolSpec(
    'engine_explain_redline', 'engine', '负荷红线依据',
    '用排队论（Kingman 公式 / VUT 方程）解释为什么周负荷红线定在 85%：'
    '给出各利用率下的等待时间放大倍数，以及预留插单槽后的有效利用率。',
    {'mean_service_min': {'type': 'number', 'description': '平均加工时间（分钟），默认 120'}},
    [], engine_explain_redline, readonly=True, tags=['解释', '理论']))


# --------------------------------------------------------------------------
# openJiuwen ToolCard 绑定（有 SDK 就用真的，没有就纯本地函数）
# --------------------------------------------------------------------------
_SDK_TOOLS: dict[str, Any] = {}
_SDK_OK = False
# pending / ready / unavailable。导入 openjiuwen 要 20 秒上下（它要注册一堆
# parser、加载 milvus 那套），所以不放在模块导入期做——那样 `python app/server.py`
# 要等半分钟才起来。改成后台线程绑定：服务立刻可用，工具先走本地函数实现
# （结果完全一样），SDK 绑好后自动切过去。
_SDK_STATE = 'pending'
_SDK_LOCK = threading.Lock()
_SDK_THREAD: threading.Thread | None = None


def _build_sdk_tools() -> None:
    global _SDK_OK, _SDK_STATE
    try:
        from openjiuwen.core.foundation.tool import LocalFunction, ToolCard
    except Exception:
        with _SDK_LOCK:
            _SDK_STATE = 'unavailable'
        return
    try:
        for spec in TOOLS.values():
            card = ToolCard(
                name=spec.name,
                description=f'{spec.title}：{spec.description}',
                input_params={'type': 'object', 'properties': spec.params,
                              'required': spec.required},
            )
            _SDK_TOOLS[spec.name] = LocalFunction(card=card, func=spec.func)
        _SDK_OK = bool(_SDK_TOOLS)
    except Exception:
        _SDK_TOOLS.clear()
        _SDK_OK = False
    with _SDK_LOCK:
        _SDK_STATE = 'ready' if _SDK_OK else 'unavailable'


def warm_sdk_async() -> None:
    """后台把工具绑到 openJiuwen ToolCard 上，不阻塞服务启动。"""
    global _SDK_THREAD
    with _SDK_LOCK:
        if _SDK_THREAD is not None or _SDK_STATE != 'pending':
            return
        _SDK_THREAD = threading.Thread(target=_build_sdk_tools,
                                       name='ojw-sdk-bind', daemon=True)
        _SDK_THREAD.start()


def sdk_state() -> dict:
    with _SDK_LOCK:
        state = _SDK_STATE
    return {'state': state, 'bound': len(_SDK_TOOLS), 'total': len(TOOLS)}


def wait_sdk(timeout: float = 60.0) -> bool:
    """等 SDK 绑好（测试/自检用）。返回是否就绪。"""
    warm_sdk_async()
    t = _SDK_THREAD
    if t is not None:
        t.join(timeout)
    return _SDK_OK

_CALL_LOG: list[dict] = []

# 只读工具的结果短缓存：SAP 每次调用要起 sapcli 子进程，8-16 秒。
# Agent 编排时经常连着调两次同一个取数工具，缓存能省掉一半等待。
_CACHE: dict[str, tuple[float, Any]] = {}
_CACHE_TTL = 60.0


def _cache_key(name: str, args: dict) -> str:
    return name + '|' + json.dumps(args, ensure_ascii=False, sort_keys=True)


def invoke(name: str, args: dict | None = None, *, actor: str = 'agent') -> dict:
    """Agent 调工具的唯一入口。统一计时、统一留痕、统一报真实/降级。"""
    import asyncio

    def _in_running_loop() -> bool:
        """判断当前是否已在事件循环里。

        SDK 的 LocalFunction.invoke 是 async，需要 asyncio.run 驱动；
        但工具可能被另一个 async 上下文（比如 ToolCard 包装后的回调）调用，
        这时再 asyncio.run 会报 "coroutine was never awaited"。
        检测到已在循环里就直接走本地函数实现，结果一致且不产生告警。
        """
        try:
            asyncio.get_running_loop()
            return True
        except RuntimeError:
            return False

    args = dict(args or {})
    spec = TOOLS.get(name)
    if spec is None:
        return {'ok': False, 'tool': name, 'error': f'未注册的工具: {name}',
                'available': sorted(TOOLS), 'kind': '', 'mode': 'rejected',
                'transport': 'none', 'ms': 0.0, 'result': None}

    # 只读工具走短缓存
    ck = _cache_key(name, args) if spec.readonly else ''
    if ck:
        hit = _CACHE.get(ck)
        if hit and (time.time() - hit[0]) < _CACHE_TTL:
            cached = hit[1]
            _CALL_LOG.append({
                'tool': name, 'kind': spec.kind, 'title': spec.title, 'args': args,
                'ok': cached.get('ok', False), 'mode': cached.get('mode', ''),
                'transport': 'cache', 'ms': 0.0, 'actor': actor,
                'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'error': '',
            })
            return dict(cached, cached=True)

    t0 = time.time()
    used_sdk = False
    payload: Any = None
    error = ''

    if _SDK_OK and name in _SDK_TOOLS and not _in_running_loop():
        try:
            coro = _SDK_TOOLS[name].invoke(args)
            payload = asyncio.run(coro) if asyncio.iscoroutine(coro) else coro
            used_sdk = True
        except Exception as exc:
            error = f'SDK 调用失败，回落本地: {type(exc).__name__}: {exc}'
            payload = None

    if payload is None:
        try:
            payload = spec.func(**args)
        except Exception as exc:
            payload = {'mode': 'error', 'error': f'{type(exc).__name__}: {exc}'}

    ms = round((time.time() - t0) * 1000, 1)
    mode = (payload or {}).get('mode', '') if isinstance(payload, dict) else ''
    ok = isinstance(payload, dict) and mode not in ('error', 'degraded')
    if isinstance(payload, dict) and mode == 'degraded':
        ok = False

    record = {
        'tool': name, 'kind': spec.kind, 'title': spec.title,
        'args': args, 'ok': ok, 'mode': mode,
        'transport': 'openjiuwen_toolcard' if used_sdk else 'local_function',
        'ms': ms, 'actor': actor,
        'at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'error': error or ((payload or {}).get('error', '') if isinstance(payload, dict) else ''),
    }
    _CALL_LOG.append(record)
    if len(_CALL_LOG) > 500:
        del _CALL_LOG[:100]

    out = {'ok': ok, 'tool': name, 'kind': spec.kind, 'mode': mode,
           'transport': record['transport'], 'ms': ms, 'result': payload,
           'error': record['error'], 'cached': False}
    if ck and ok:
        _CACHE[ck] = (time.time(), out)
    return out


def clear_cache() -> None:
    _CACHE.clear()


def catalog() -> list[dict]:
    """给界面看的工具清单。"""
    return [
        {'name': s.name, 'kind': s.kind, 'title': s.title,
         'description': s.description, 'readonly': s.readonly,
         'params': sorted(s.params), 'required': s.required,
         'requires': s.requires, 'tags': s.tags,
         'sdk_bound': s.name in _SDK_TOOLS}
        for s in sorted(TOOLS.values(), key=lambda x: (x.kind, x.name))
    ]


def call_log(limit: int = 30) -> list[dict]:
    return list(reversed(_CALL_LOG[-limit:]))


def stats() -> dict:
    total = len(_CALL_LOG)
    ok = sum(1 for r in _CALL_LOG if r['ok'])
    with _SDK_LOCK:
        state = _SDK_STATE
    return {
        'tools': len(TOOLS),
        'sdk_bound': len(_SDK_TOOLS),
        'sdk_ok': _SDK_OK,
        # pending=还在后台绑（服务已经可用）；ready=已绑好；unavailable=没装 SDK
        'sdk_state': state,
        'calls': total,
        'ok': ok,
        'failed': total - ok,
        'by_kind': {k: sum(1 for s in TOOLS.values() if s.kind == k)
                    for k in ('sap', 'oa', 'engine')},
    }


if __name__ == '__main__':
    print(json.dumps({'stats': stats(), 'catalog': catalog()},
                     ensure_ascii=False, indent=2))
