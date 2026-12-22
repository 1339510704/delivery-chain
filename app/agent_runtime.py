# -*- coding: utf-8 -*-
"""Agent 编排层：把用户一句话拆成对 SAP / OA 的工具调用，真执行，再汇总。

为什么要有这一层（本次架构改动的核心）：
    之前 SAP/OA 是 server.py 里直接 import 模块取数，Agent 只是个展示用的壳。
    现在反过来：Agent 先理解意图、决定调哪些工具、按顺序真调，
    server.py 只负责把请求转给 Agent。换系统只换工具，不动编排。

两层设计：
    编排（plan）   —— 决定「调什么、按什么顺序、为什么」
                     有模型 key 时走 LLM function-calling；没有就走确定性规则。
                     规则版不是"假 AI"，是把意图路由写清楚，一样真调工具。
    执行（execute）—— 逐个调 tool_registry.invoke()，每一步留痕（工具/参数/耗时/真或降级）

边界（跟 SAP/OA 侧一致，不越线）：
    - 只读为主；OA 审批只生成草稿，不自动提交
    - 任何一步降级都如实写进 trace 和最终答复，不掩盖
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
import sys

# 必须跟 server.py / ojw_bridge 用**同一个** tool_registry 模块实例。
# 写成 `from app import tool_registry` 会让 Python 载入第二份模块，
# 于是 SDK 绑定状态、工具调用日志各记各的：后台线程绑好的 SDK 在这份里看不见，
# capabilities 会一直报 pending/bound=0，而工具其实已经能走 ToolCard 通道（踩过）。
_APP_DIR = Path(__file__).resolve().parent
for _p in (str(_APP_DIR), str(_APP_DIR.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    import tool_registry as T  # noqa: E402
except ImportError:  # 被当成 app.agent_runtime 导入时的兜底
    from app import tool_registry as T  # noqa: E402

MODEL_CFG = ROOT / 'config' / 'model.json'


@dataclass
class Step:
    tool: str
    args: dict = field(default_factory=dict)
    why: str = ''
    # 执行后回填
    ok: bool = False
    mode: str = ''
    transport: str = ''
    ms: float = 0.0
    summary: str = ''
    error: str = ''
    result: Any = None

    def as_dict(self) -> dict:
        return {'tool': self.tool, 'args': self.args, 'why': self.why,
                'ok': self.ok, 'mode': self.mode, 'transport': self.transport,
                'ms': self.ms, 'summary': self.summary, 'error': self.error}


# --------------------------------------------------------------------------
# 意图识别
# --------------------------------------------------------------------------
INTENT_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    # 顺序即优先级。系统状态要排在 OA 之前：问「SAP 和 OA 通不通」时，
    # 关键词里有 OA，但真正意图是连通性，不能被 OA 审批抢走（实测踩过）。
    ('system_status', '系统连接状态',
     ('通不通', '能不能连', '连接', '自检', '检查系统', '在线', '可达', '掉线')),
    ('oa_approval', 'OA 流程与审批',
     ('审批', '流程', '待办', '签核', '同意', '退回', '流程号')),
    ('material', '物料与净需求',
     ('缺料', '净需求', '物料', '齐套', '库存', '原纸')),
    ('planned_order', '计划订单',
     ('计划订单', 'plaf', 'PLAF', '计划单')),
    ('explain_confidence', '把握度拆解',
     ('把握度', '为什么只有', '为什么是', '拆开', '原因', '凭什么')),
    # 插单要排在交期之前：「插单能排吗」里有「能」也有「排」，
    # 不提前拦截会被判成交期承诺，去跑三档交期，答非所问。
    ('insert', '插单代价',
     ('插单', '插一张', '插一个', '急单', '加急单', '临时单')),
    ('delivery_date', '交期承诺',
     # '能交' 单独列出来：口语里问交期几乎都说「下周三能交吗」「这个能交吗」，
     # 老版本只认「哪天能交」，导致 README 和答辩稿里的旗舰问句被判成「整体概览」，
     # 进而去查 SAP/OA 全部失败。实测踩过。
     ('交期', '能交', '交得了', '来得及', '几天能', '哪天能交', '什么时候交',
      '能不能接', '排产', '排程', '交期答复', '承诺')),
]


def detect_intent(text: str) -> tuple[str, str]:
    t = (text or '').strip()
    for key, label, words in INTENT_RULES:
        if any(w in t for w in words):
            return key, label
    return 'overview', '整体概览'


def _extract_order_no(text: str) -> str:
    """从话里抠订单号（SAP 生产订单是 12 位数字）。"""
    m = re.search(r'\b(\d{10,12})\b', text or '')
    return m.group(1) if m else ''


def _extract_requestid(text: str) -> int:
    m = re.search(r'(?:流程号|单号|requestid)\D{0,4}(\d{1,10})', text or '', re.I)
    if m:
        return int(m.group(1))
    m2 = re.search(r'\b(\d{4,9})\b', text or '')
    return int(m2.group(1)) if m2 else 0


def _extract_qty(text: str) -> int:
    """从话里抠插单数量：「8 万只」「80000 只」「3.5 万个」都能认。"""
    t = (text or '').replace(',', '').replace('，', '')
    m = re.search(r'(\d+(?:\.\d+)?)\s*万', t)
    if m:
        return int(float(m.group(1)) * 10000)
    m = re.search(r'(\d{3,7})\s*(?:只|个|箱|件)', t)
    if m:
        return int(m.group(1))
    return 0


_WEEKDAY = {'一': 0, '二': 1, '三': 2, '四': 3, '五': 4, '六': 5, '日': 6, '天': 6}


def _extract_due(text: str) -> str:
    """从话里抠要求交期：「下周三」「本周五」「11月18日」都认，认不出返回空串。

    不认的话只能落到默认值，用户说「下周三」而系统按周五算，
    数字看着对，其实答的不是同一个问题。
    """
    from datetime import date as _date, timedelta as _td
    t = text or ''
    m = re.search(r'(下周|本周|这周|下周|周|星期)([一二三四五六日天])', t)
    if m:
        base = _date(2026, 11, 16)          # 演示基准周，和引擎一致
        if m.group(1) == '下周':
            base = base + _td(days=7)
        return (base + _td(days=_WEEKDAY[m.group(2)])).isoformat()
    m = re.search(r'(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]', t)
    if m:
        return _date(2026, int(m.group(1)), int(m.group(2))).isoformat()
    return ''


# --------------------------------------------------------------------------
# 规则编排
# --------------------------------------------------------------------------
def rule_plan(text: str) -> list[Step]:
    intent, _ = detect_intent(text)
    order_no = _extract_order_no(text)
    # 没配 SAP 的人（评委、外部试用者）也得能演示：
    # 走仓库自带的演示订单 + 同一套真算法，mode 标 local_demo 以示区分。
    has_sap = T.sap_configured()

    if intent == 'insert':
        qty = _extract_qty(text) or 80000
        due = _extract_due(text)
        args = {'qty': qty}
        if due:
            args['due'] = due
        return [
            Step('engine_insert_scenarios', args,
                 '把这张插单按「保交期 / 降级排队 / 拒单」各真排一遍，'
                 '算出推迟天数和额外成本，再按 Pareto 支配挑出该摆给用户的方案'),
        ]
    if intent == 'delivery_date':
        if not has_sap:
            return [
                Step('local_query_demo_orders', {'limit': 10},
                     '没配 SAP，改用仓库自带演示订单（排程算法仍是同一套）'),
                Step('local_run_schedule', {'order_id': order_no, 'iters': 300},
                     '对目标订单跑工序级有限产能 + 模拟退火，出三档交期'),
            ]
        return [
            Step('sap_query_production_orders', {'limit': 10},
                 '排产对象是生产订单，先取真表'),
            Step('sap_run_schedule', {'order_no': order_no, 'iters': 300},
                 '对目标订单跑工序级有限产能 + 模拟退火，出三档交期'),
        ]
    if intent == 'explain_confidence':
        return [
            Step('engine_explain_confidence', {'order_no': order_no, 'iters': 300},
                 '把把握度逐项拆开，说清每一项扣了多少'),
        ]
    if intent == 'material':
        if not has_sap:
            return [
                Step('local_query_demo_orders', {'limit': 10},
                     '没配 SAP，用演示订单里的物料信息顶一下，如实标注来源'),
            ]
        return [
            Step('sap_query_net_requirements', {'limit': 10}, '净需求在 MDRS 表，直接读真数据'),
        ]
    if intent == 'planned_order':
        if not has_sap:
            return [
                Step('local_query_demo_orders', {'limit': 10},
                     '没配 SAP，用演示订单顶一下，如实标注来源'),
            ]
        return [
            Step('sap_query_planned_orders', {'limit': 10}, '计划订单在 PLAF 表'),
        ]
    if intent == 'oa_approval':
        rid = _extract_requestid(text)
        steps = [Step('oa_get_user_id', {}, '查流程前先拿到当前账号的 userid')]
        if rid:
            steps.append(Step('oa_get_workflow', {'requestid': rid},
                              f'查流程 {rid} 的当前节点与表单'))
            steps.append(Step('oa_build_approval_draft',
                              {'requestid': rid, 'remark': '交付链生成', 'action': 'submit'},
                              '生成审批草稿（不提交，等人工确认）'))
        return steps
    if intent == 'system_status':
        return [
            Step('sap_check_connection', {}, '确认 SAP 300 测试机可达'),
            Step('oa_check_connection', {}, '确认 OA 测试机可达'),
        ]
    # overview：把 SAP 三类真实数据都看一眼
    return [
        Step('sap_query_production_orders', {'limit': 5}, '看生产订单'),
        Step('sap_query_net_requirements', {'limit': 5}, '看净需求'),
        Step('oa_check_connection', {}, '看 OA 是否可达'),
    ]


# --------------------------------------------------------------------------
# LLM 编排（配了模型才走这条）
# --------------------------------------------------------------------------
def _model_cfg() -> dict:
    if not MODEL_CFG.is_file():
        return {}
    try:
        return json.loads(MODEL_CFG.read_text(encoding='utf-8'))
    except Exception:
        return {}


def llm_available() -> bool:
    c = _model_cfg()
    return bool(c.get('api_key') and c.get('api_base') and c.get('model'))


def llm_plan(text: str) -> list[Step] | None:
    """让模型自己决定调哪些工具。失败返回 None，由调用方回落到规则。"""
    cfg = _model_cfg()
    if not llm_available():
        return None
    import urllib.request

    tools = [{'type': 'function',
              'function': {'name': s['name'],
                           'description': s['description'],
                           'parameters': {'type': 'object',
                                          'properties': s['params'] and {} or {},
                                          'required': s['required']}}}
             for s in T.catalog()]
    # 参数 schema 从 ToolSpec 取完整版
    for t in tools:
        spec = T.TOOLS[t['function']['name']]
        t['function']['parameters'] = {'type': 'object', 'properties': spec.params,
                                       'required': spec.required}
    body = {
        'model': cfg['model'],
        'messages': [
            {'role': 'system',
             'content': ('你是交付链的业务编排器。根据用户问题，选择需要调用的工具并给出参数。'
                         '只选真正必要的工具，按依赖顺序排列。订单号未知时留空字符串。')},
            {'role': 'user', 'content': text},
        ],
        'tools': tools,
        'tool_choice': 'auto',
        'temperature': 0,
    }
    req = urllib.request.Request(
        cfg['api_base'].rstrip('/') + '/chat/completions',
        data=json.dumps(body).encode('utf-8'),
        headers={'Content-Type': 'application/json',
                 'Authorization': 'Bearer ' + cfg['api_key']},
        method='POST')
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read())
        calls = (data['choices'][0]['message'] or {}).get('tool_calls') or []
        steps: list[Step] = []
        for c in calls:
            fn = c.get('function') or {}
            name = fn.get('name', '')
            if name not in T.TOOLS:
                continue
            try:
                args = json.loads(fn.get('arguments') or '{}')
            except Exception:
                args = {}
            steps.append(Step(name, args, '模型编排'))
        return steps or None
    except Exception:
        return None


def plan(text: str) -> tuple[list[Step], str]:
    """返回 (步骤, 编排方式)。"""
    if llm_available():
        steps = llm_plan(text)
        if steps:
            return steps, 'llm'
    return rule_plan(text), 'rule'


# --------------------------------------------------------------------------
# 执行
# --------------------------------------------------------------------------
def _summarize(name: str, res: Any) -> str:
    if not isinstance(res, dict):
        return ''
    if name.startswith('sap_query'):
        n = res.get('count', 0)
        rows = res.get('rows') or []
        first = ''
        if rows:
            first = str(rows[0].get('order_no') or rows[0].get('material_no') or '')
        return f"取到 {n} 条{'，首条 ' + first if first else ''}"
    if name == 'sap_run_schedule':
        pr = (res.get('result') or {}).get('promise') or {}
        return (f"{res.get('order_no')} 三档 {pr.get('earliest')}/{pr.get('likely')}/"
                f"{pr.get('latest')}，把握度 {pr.get('confidence')}")
    if name == 'engine_explain_confidence':
        return f"把握度 {res.get('confidence')}"
    if name == 'sap_check_connection':
        return f"SAP {'连通' if res.get('ok') else '未连通'}"
    if name == 'oa_check_connection':
        return f"OA {'连通，userid ' + str(res.get('userid')) if res.get('ok') else '未连通'}"
    if name == 'oa_get_user_id':
        return f"userid={res.get('userid')}"
    if name == 'oa_get_workflow':
        wf = res.get('workflow') or {}
        return f"{wf.get('requestName', '')} / 当前节点 {wf.get('currentNodeName', '')}"
    if name == 'oa_build_approval_draft':
        d = res.get('draft') or {}
        return f"草稿{'可执行' if d.get('executable') else '不可执行'}"
    return ''


def execute(steps: list[Step], actor: str = 'agent') -> list[Step]:
    for st in steps:
        r = T.invoke(st.tool, st.args, actor=actor)
        st.ok = bool(r.get('ok'))
        st.mode = str(r.get('mode') or '')
        st.transport = str(r.get('transport') or '')
        st.ms = float(r.get('ms') or 0)
        st.error = str(r.get('error') or '')
        st.result = r.get('result')
        st.summary = _summarize(st.tool, st.result)
    return steps


# --------------------------------------------------------------------------
# 汇总成中文答复
# --------------------------------------------------------------------------
def synthesize(question: str, intent: str, label: str, steps: list[Step]) -> str:
    ok = [s for s in steps if s.ok]
    bad = [s for s in steps if not s.ok]

    if intent == 'insert' and ok:
        res = ok[0].result or {}
        ins = res.get('insert') or {}
        front = res.get('pareto_front') or []
        rec = res.get('recommended') or {}
        lines = ['插单 %s 只（要求交期 %s）按三种方式各真排了一遍，代价如下：'
                 % (ins.get('qty'), ins.get('due')), '']
        no_aff = True
        for s in (res.get('scenarios') or []):
            aff = (s.get('details') or {}).get('affected') or []
            if aff:
                no_aff = False
            lines.append('- 方案 %s %s（%s）：推迟 %.1f 天，额外成本 %s 元，挤掉 %d 单'
                         % (s.get('code'), s.get('name'),
                            '前沿' if s.get('code') in front else '被支配',
                            float(s.get('slip_days') or 0),
                            format(int(round(float(s.get('cost') or 0))), ','), len(aff)))
            for a in aff[:5]:
                lines.append('    %s %s → %s（推迟 %d 天%s）'
                             % (a.get('order_id'), a.get('old'), a.get('new'),
                                int(a.get('slip_days') or 0),
                                '，已确认' if a.get('confirmed') else '，询单'))
        if rec:
            lines.append('')
            lines.append('推荐 %s %s：%s' % (rec.get('code'), rec.get('name'), rec.get('why')))
        if no_aff:
            lines.append('')
            lines.append('注意：这一周还有富余产能，这张插单没挤掉任何在制订单，'
                         '所以 A/B 的代价都是 0——是现在接得住，不是算法没算。')
        return '\n'.join(lines)

    if intent == 'delivery_date' and ok:
        sched = next((s for s in steps
                      if s.tool in ('sap_run_schedule', 'local_run_schedule') and s.ok), None)
        if sched:
            res = sched.result or {}
            pr = (res.get('result') or {}).get('promise') or {}
            lines = [
                f"订单 {res.get('order_no')}（物料 {res.get('material')}，数量 {res.get('qty')}）",
                f"三档交期：最早 {pr.get('earliest')}，最可能 {pr.get('likely')}，最晚 {pr.get('latest')}",
                f"把握度 {pr.get('confidence')}。",
                "这个日期是工序级有限产能加模拟退火算出来的，不是模型编的。",
            ]
            if res.get('mode') == 'local_demo':
                lines.append(f"数据来源：{res.get('source')}——"
                             "订单是仓库自带的演示数据，算法和真实接入时完全一样。")
            if bad:
                lines.append('注意：' + '；'.join(f'{s.tool} 失败（{s.error or s.mode}）' for s in bad))
            return '\n'.join(lines)

    if intent == 'explain_confidence' and ok:
        res = ok[0].result or {}
        return (f"订单 {res.get('order_no')} 的把握度是 {res.get('confidence')}。"
                f"三档交期 {res.get('earliest')}/{res.get('likely')}/{res.get('latest')}。"
                "每一项扣减原因都在答复单里逐条列出，可以直接给客户看。")

    if intent == 'oa_approval':
        parts = []
        for s in steps:
            if not s.ok:
                parts.append(f"{s.tool}：{s.error or s.mode}")
                continue
            if s.tool == 'oa_get_workflow':
                wf = (s.result or {}).get('workflow') or {}
                parts.append(
                    f"流程《{wf.get('requestName') or wf.get('workflowName')}》"
                    f"（{wf.get('workflowTypeName') or '未分类'}）"
                    f"当前在「{wf.get('currentNodeName')}」节点，"
                    f"发起人 {wf.get('creatorName') or '—'}，"
                    f"已走 {wf.get('node_count', 0)} 个节点、{wf.get('field_count', 0)} 个表单字段。")
            elif s.tool == 'oa_build_approval_draft':
                d = (s.result or {}).get('draft') or {}
                parts.append('审批草稿已生成（未提交）：' +
                             ('参数齐全，可由有权限的账号在 OA 执行。'
                              if d.get('executable')
                              else '缺少 ' + '、'.join(d.get('missing') or ['流程或权限'])))
        return '\n'.join(parts) or 'OA 侧没有拿到结果。'

    if intent == 'system_status':
        out = []
        for s in steps:
            if s.tool == 'sap_check_connection':
                out.append('SAP 300 测试机：' + ('连通' if s.ok else f'未连通（{s.error or s.mode}）'))
            elif s.tool == 'oa_check_connection':
                r = s.result or {}
                out.append('OA 测试机：' + (f"连通，账号 userid {r.get('userid')}" if s.ok else '未连通'))
        return '\n'.join(out)

    if intent in ('material', 'planned_order') and ok:
        r = ok[0].result or {}
        rows = r.get('rows') or []
        if r.get('mode') == 'local_demo':
            head = f"没配 SAP，用仓库自带演示订单顶一下，共 {len(rows)} 条。"
            if rows:
                sample = '；'.join(str(x.get('product') or '') for x in rows[:3])
                head += f" 前几个产品：{sample}。"
            head += ' 配好 config/sap.json 后就是 MDRS 真表数据。'
        else:
            head = f"从 {r.get('table')} 取到 {len(rows)} 条。"
            if rows:
                sample = '；'.join(str(x.get('material_no') or x.get('material') or '') for x in rows[:3])
                head += f" 前几条物料：{sample}。"
        return head

    # overview / 兜底
    out = []
    for s in steps:
        out.append(('✓ ' if s.ok else '✗ ') + s.summary if s.summary
                   else f"{'✓' if s.ok else '✗'} {s.tool}（{s.mode or s.error}）")
    return '\n'.join(out) or '没有可汇总的结果。'


def run(question: str, actor: str = 'agent') -> dict:
    """跑一次完整编排，返回可直接给界面/接口的结果。"""
    t0 = time.time()
    intent, label = detect_intent(question)
    steps, planner = plan(question)
    execute(steps, actor=actor)
    answer = synthesize(question, intent, label, steps)

    ok_steps = sum(1 for s in steps if s.ok)
    return {
        'question': question,
        'intent': intent,
        'intent_label': label,
        'planner': planner,
        'llm_available': llm_available(),
        'steps': [s.as_dict() for s in steps],
        'answer': answer,
        'ok': ok_steps == len(steps) and len(steps) > 0,
        'tool_calls': len(steps),
        'ok_calls': ok_steps,
        'total_ms': round((time.time() - t0) * 1000, 1),
        'sources': sorted({T.TOOLS[s.tool].kind for s in steps if s.tool in T.TOOLS}),
    }


def capabilities() -> dict:
    return {
        'planner': 'llm' if llm_available() else 'rule',
        'llm_configured': llm_available(),
        'tools': T.stats(),
        'intents': [{'key': k, 'label': l, 'triggers': list(w)}
                    for k, l, w in INTENT_RULES],
        'note': ('编排策略：配了模型走 LLM function-calling，没配走确定性意图路由；'
                 '两种方式都真调 SAP/OA 工具，不返回假数据。'),
    }


if __name__ == '__main__':
    q = sys.argv[1] if len(sys.argv) > 1 else '400000227273 这张单哪天能交'
    print(json.dumps(run(q), ensure_ascii=False, indent=2))
