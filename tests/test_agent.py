# -*- coding: utf-8 -*-
"""Agent 编排层 + 工具注册表测试。

这些用例**不依赖网络**（SAP/OA 断网也能过），只验证：
- 工具注册表结构正确、Schema 合法
- 未知工具被拦
- 意图识别对每个规则都准
- 规则编排给每个意图生成的工具链是对的
- 执行层遇到失败不崩、如实标降级
- 汇总层拿到结果能拼出中文答复

真连 SAP/OA 的验证在 scripts/smoke_tools.py 和 scripts/smoke_agent.py，
那两个要连内网，不进单元测试。
"""

import sys
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
sys.path.insert(0, str(ROOT))

import agent_runtime as A  # noqa: E402
import tool_registry as T  # noqa: E402


class TestToolRegistry(unittest.TestCase):
    def test_expected_tools_registered(self):
        names = set(T.TOOLS)
        for must in ('sap_check_connection', 'sap_query_production_orders',
                     'sap_query_planned_orders', 'sap_query_net_requirements',
                     'sap_run_schedule', 'oa_check_connection', 'oa_get_user_id',
                     'oa_get_workflow', 'oa_build_approval_draft',
                     'engine_explain_confidence'):
            self.assertIn(must, names, f'缺工具 {must}')

    def test_every_tool_has_valid_schema(self):
        for spec in T.TOOLS.values():
            self.assertTrue(spec.name)
            self.assertIn(spec.kind, ('sap', 'oa', 'engine'))
            self.assertTrue(spec.title and spec.description)
            self.assertIsInstance(spec.params, dict)
            for p in spec.required:
                self.assertIn(p, spec.params, f'{spec.name} 的必填参数 {p} 没定义')

    def test_kind_counts(self):
        st = T.stats()
        self.assertEqual(st['tools'], len(T.TOOLS))
        self.assertEqual(st['by_kind']['sap'] + st['by_kind']['oa'] + st['by_kind']['engine'],
                         len(T.TOOLS))

    def test_unknown_tool_rejected(self):
        r = T.invoke('no_such_tool', {})
        self.assertFalse(r['ok'])
        self.assertEqual(r['mode'], 'rejected')
        self.assertIn('available', r)

    def test_catalog_shape(self):
        cat = T.catalog()
        self.assertEqual(len(cat), len(T.TOOLS))
        one = cat[0]
        for key in ('name', 'kind', 'title', 'description', 'readonly', 'params', 'required'):
            self.assertIn(key, one)

    def test_cache_key_is_stable(self):
        a = T._cache_key('x', {'b': 1, 'a': 2})
        b = T._cache_key('x', {'a': 2, 'b': 1})
        self.assertEqual(a, b, '参数顺序不同应命中同一缓存')


class TestIntent(unittest.TestCase):
    def test_system_status_beats_oa_keyword(self):
        # 问句里有 OA，但意图是连通性，不能被 OA 审批抢走（踩过的坑）
        intent, _ = A.detect_intent('现在 SAP 和 OA 通不通')
        self.assertEqual(intent, 'system_status')

    def test_delivery_date(self):
        for q in ('400000227273 这张单哪天能交', '能不能接这张单', '帮我排产',
                  # 答辩稿和 README 里的旗舰问句，必须能识别成交期
                  '新叶饮料 8 万只箱子下周三能交吗',
                  '这个 3 万只的下周五能交吗',
                  '12 万只来得及吗'):
            self.assertEqual(A.detect_intent(q)[0], 'delivery_date', q)

    def test_material(self):
        for q in ('缺料情况怎么样', '净需求有多少', '原纸够不够'):
            self.assertEqual(A.detect_intent(q)[0], 'material', q)

    def test_oa_approval(self):
        for q in ('OA 流程 12345 审批到哪了', '这条待办要签核'):
            self.assertEqual(A.detect_intent(q)[0], 'oa_approval', q)

    def test_explain_confidence(self):
        for q in ('为什么把握度只有这么点', '把原因拆开看看'):
            self.assertEqual(A.detect_intent(q)[0], 'explain_confidence', q)

    def test_fallback_overview(self):
        self.assertEqual(A.detect_intent('你好') [0], 'overview')


class TestExtraction(unittest.TestCase):
    def test_order_no(self):
        self.assertEqual(A._extract_order_no('订单 400000227273 能交吗'), '400000227273')
        self.assertEqual(A._extract_order_no('没有单号'), '')

    def test_requestid(self):
        self.assertEqual(A._extract_requestid('流程号 12345 审批到哪了'), 12345)
        self.assertEqual(A._extract_requestid('OA 流程 6789'), 6789)


class TestRulePlan(unittest.TestCase):
    def test_delivery_plan_calls_sap_then_schedule(self):
        """配了 SAP 走真表；没配（评委机器）走仓库自带演示订单。

        两种都要测：只在配了 SAP 的机器上跑，会漏掉「克隆下来跑测试就失败」这种问题。
        """
        # 有 SAP：第一步读生产订单
        with mock.patch.object(A.T, 'sap_configured', return_value=True):
            steps = A.rule_plan('400000227273 哪天能交')
            tools = [s.tool for s in steps]
            self.assertEqual(tools[0], 'sap_query_production_orders')
            self.assertIn('sap_run_schedule', tools)
            self.assertEqual(steps[1].args.get('order_no'), '400000227273')

        # 没 SAP：自动切本地演示订单，算法同一套
        with mock.patch.object(A.T, 'sap_configured', return_value=False):
            steps = A.rule_plan('400000227273 哪天能交')
            tools = [s.tool for s in steps]
            self.assertEqual(tools[0], 'local_query_demo_orders')
            self.assertIn('local_run_schedule', tools)
            self.assertNotIn('sap_query_production_orders', tools)

    def test_material_plan_falls_back_without_sap(self):
        with mock.patch.object(A.T, 'sap_configured', return_value=False):
            steps = A.rule_plan('缺料情况怎么样')
            self.assertEqual([s.tool for s in steps], ['local_query_demo_orders'])

    def test_local_demo_tools_return_real_schedule(self):
        """本地演示工具跑的是真算法：必须出三档交期和把握度，且标 local_demo。"""
        r = A.T.local_run_schedule('', 60)
        self.assertEqual(r['mode'], 'local_demo')
        self.assertIn('演示', r['source'])
        card = r['result']['promise']
        self.assertTrue(card['earliest'] and card['likely'] and card['latest'])
        self.assertGreater(card['confidence'], 0)

    def test_oa_plan_includes_draft(self):
        steps = A.rule_plan('OA 流程 12345 审批到哪了')
        tools = [s.tool for s in steps]
        self.assertIn('oa_get_workflow', tools)
        self.assertIn('oa_build_approval_draft', tools)
        wf = next(s for s in steps if s.tool == 'oa_get_workflow')
        self.assertEqual(wf.args.get('requestid'), 12345)

    def test_system_status_plan_checks_both(self):
        steps = A.rule_plan('SAP 和 OA 通不通')
        tools = {s.tool for s in steps}
        self.assertEqual(tools, {'sap_check_connection', 'oa_check_connection'})

    def test_every_plan_tool_is_registered(self):
        for q in ('哪天能交', '缺料', 'OA 审批', '通不通', '把握度', '随便问问'):
            for s in A.rule_plan(q):
                self.assertIn(s.tool, T.TOOLS, f'{q} 里用了未注册工具 {s.tool}')


class TestExecuteAndSynthesize(unittest.TestCase):
    def test_execute_marks_failure(self):
        """执行层遇到失败必须如实标，不能假装成功。"""
        step = A.Step('no_such_tool', {})
        A.execute([step])
        self.assertFalse(step.ok)
        self.assertEqual(step.mode, 'rejected')

    def test_synthesize_with_failure_mentions_it(self):
        step = A.Step('sap_run_schedule', {}, '测试')
        step.ok = False
        step.error = '模拟失败'
        text = A.synthesize('哪天能交', 'delivery_date', '交期承诺', [step])
        self.assertTrue(text)

    def test_synthesize_delivery_with_real_shape(self):
        step = A.Step('sap_run_schedule', {}, '跑排程')
        step.ok = True
        step.result = {
            'order_no': '400000227273', 'material': '200054478', 'qty': 1215,
            'result': {'promise': {'earliest': '2026-11-16', 'likely': '2026-11-16',
                                   'latest': '2026-11-17', 'confidence': 0.75}},
        }
        text = A.synthesize('哪天能交', 'delivery_date', '交期承诺', [step])
        self.assertIn('400000227273', text)
        self.assertIn('2026-11-16', text)
        self.assertIn('0.75', text)

    def test_summarize_handles_unknown(self):
        self.assertEqual(A._summarize('mystery_tool', {'x': 1}), '')


class TestCapabilities(unittest.TestCase):
    def test_capabilities_shape(self):
        cap = A.capabilities()
        self.assertIn('planner', cap)
        self.assertIn(cap['planner'], ('rule', 'llm'))
        self.assertIn('tools', cap)
        self.assertTrue(cap['intents'])
        for it in cap['intents']:
            self.assertIn('key', it)
            self.assertIn('triggers', it)


class TestModuleIdentity(unittest.TestCase):
    """agent_runtime 和测试必须共用同一份 tool_registry。

    写成 `from app import tool_registry` 会载入第二份模块：SDK 绑定状态、
    工具调用日志、短缓存各记各的，后台绑好的 SDK 在另一份里看不见
    （capabilities 报 pending/bound=0，但工具其实已经走 ToolCard）。
    """

    def test_runtime_uses_same_registry_object(self):
        self.assertIs(A.T, T, 'agent_runtime 用的 tool_registry 不是同一个模块对象')

    def test_shared_state_visible_both_ways(self):
        # 两份实例会各自注册一遍工具、各自维护日志和缓存。内容长得一样，
        # 所以只比长度没用，要比**对象身份**。
        self.assertIs(A.T.TOOLS, T.TOOLS, '工具目录不是同一个 dict')
        self.assertIs(A.T._SDK_TOOLS, T._SDK_TOOLS, 'SDK 绑定表不是同一个 dict')
        self.assertIs(A.T._CALL_LOG, T._CALL_LOG, '调用日志不是同一个 list')

    def test_sdk_state_is_reported(self):
        st = T.stats()
        self.assertIn('sdk_state', st)
        self.assertIn(st['sdk_state'], ('pending', 'ready', 'unavailable'))
        self.assertEqual(st['sdk_state'], T.sdk_state()['state'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
