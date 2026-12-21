# -*- coding: utf-8 -*-
"""泛微 E9 OA 连接器测试。

不依赖网络：把 SOAP 响应喂进去测解析。
重点覆盖两个踩过的坑：
1. E9 的 XML 带命名空间前缀（``<ns1:out>``），写死 ``<out>`` 的正则会漏
2. 发起人字段叫 ``creatorName`` 不是 ``creater``；表单是三个平行数组
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'app'))

from connectors import oa_e9  # noqa: E402

# 真实响应结构（取自 requestid=12345 的实测返回，已精简）
SAMPLE = '''<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
<soap:Body><ns1:getWorkflowRequestResponse xmlns:ns1="webservices.services.weaver.com.cn">
<ns1:out>
<requestId xmlns="http://webservices.workflow.weaver">12345</requestId>
<requestName xmlns="http://webservices.workflow.weaver">38 集团-领料流程-王丽华-2018-09-14</requestName>
<workflowId xmlns="http://webservices.workflow.weaver">180</workflowId>
<workflowName xmlns="http://webservices.workflow.weaver">CK-WG-002 集团-领料流程（废）</workflowName>
<workflowTypeName xmlns="http://webservices.workflow.weaver">仓库管理</workflowTypeName>
<creatorId xmlns="http://webservices.workflow.weaver">2221</creatorId>
<creatorName xmlns="http://webservices.workflow.weaver">王丽华</creatorName>
<createTime xmlns="http://webservices.workflow.weaver">2018-09-14 11:18:30</createTime>
<currentNodeId xmlns="http://webservices.workflow.weaver">2014</currentNodeId>
<currentNodeName xmlns="http://webservices.workflow.weaver">归档</currentNodeName>
<lastOperatorName xmlns="http://webservices.workflow.weaver"></lastOperatorName>
<fieldName xmlns="http://webservices.workflow.weaver">wlbht</fieldName>
<fieldShowName xmlns="http://webservices.workflow.weaver">物料编号T</fieldShowName>
<fieldValue xmlns="http://webservices.workflow.weaver">200054478</fieldValue>
<fieldName xmlns="http://webservices.workflow.weaver">sl</fieldName>
<fieldShowName xmlns="http://webservices.workflow.weaver">数量</fieldShowName>
<fieldValue xmlns="http://webservices.workflow.weaver">1215</fieldValue>
<nodeName xmlns="http://webservices.workflow.weaver">110.物管部账务员SAP</nodeName>
<operatorName xmlns="http://webservices.workflow.weaver">宋营营</operatorName>
<operatorDept xmlns="http://webservices.workflow.weaver">物管部</operatorDept>
<operateDate xmlns="http://webservices.workflow.weaver">2018-09-14</operateDate>
<operateTime xmlns="http://webservices.workflow.weaver">14:10:39</operateTime>
<operateType xmlns="http://webservices.workflow.weaver">批准</operateType>
<remark xmlns="http://webservices.workflow.weaver">同意</remark>
<nodeName xmlns="http://webservices.workflow.weaver">归档</nodeName>
<operatorName xmlns="http://webservices.workflow.weaver">王丽华</operatorName>
<operatorDept xmlns="http://webservices.workflow.weaver">仓库</operatorDept>
<operateDate xmlns="http://webservices.workflow.weaver">2018-09-14</operateDate>
<operateTime xmlns="http://webservices.workflow.weaver">15:02:10</operateTime>
<operateType xmlns="http://webservices.workflow.weaver">归档</operateType>
<remark xmlns="http://webservices.workflow.weaver"></remark>
</ns1:out></ns1:getWorkflowRequestResponse></soap:Body></soap:Envelope>'''

USERID_RESPONSE = (
    '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">'
    '<soap:Body><ns1:getUserIdResponse xmlns:ns1="webservices.services.weaver.com.cn">'
    '<ns1:out>2433</ns1:out></ns1:getUserIdResponse></soap:Body></soap:Envelope>'
)


class FakeConnector(oa_e9.OaE9Connector):
    """把网络调用换成固定响应。"""

    def __init__(self, responses, **kw):
        super().__init__(config={'baseUrl': 'http://127.0.0.1:1', 'loginid': 'tester',
                                 'password': 'x', 'system_type': 'test'}, **kw)
        self.responses = responses
        self.calls = []

    def _call(self, method, params):
        self.calls.append((method, params))
        return self.responses.get(method, (500, 'no stub'))


class TestParsing(unittest.TestCase):
    def test_pick_ignores_namespace_prefix(self):
        # 这是踩过的坑：写死 <out> 匹配不到 <ns1:out>
        self.assertEqual(oa_e9._pick(USERID_RESPONSE, 'out'), '2433')

    def test_pick_all_handles_repeated_tags(self):
        names = oa_e9._pick_all(SAMPLE, 'fieldName')
        self.assertEqual(names, ['wlbht', 'sl'])

    def test_strip_ns(self):
        self.assertEqual(oa_e9._strip_ns('ns1:out'), 'out')
        self.assertEqual(oa_e9._strip_ns('out'), 'out')


class TestGetWorkflow(unittest.TestCase):
    def setUp(self):
        self.c = FakeConnector({'getUserId': (200, USERID_RESPONSE),
                                'getWorkflowRequest': (200, SAMPLE)})

    def test_basic_fields(self):
        wf = self.c.get_workflow(12345)
        self.assertIsNotNone(wf)
        self.assertEqual(wf['requestId'], '12345')
        self.assertEqual(wf['workflowTypeName'], '仓库管理')
        self.assertEqual(wf['currentNodeName'], '归档')
        self.assertEqual(wf['createTime'], '2018-09-14 11:18:30')

    def test_creator_is_creator_name(self):
        # 字段名是 creatorName，不是 creater
        wf = self.c.get_workflow(12345)
        self.assertEqual(wf['creatorName'], '王丽华')
        self.assertEqual(wf['creatorId'], '2221')

    def test_form_fields_are_parallel_arrays(self):
        wf = self.c.get_workflow(12345)
        self.assertEqual(wf['field_count'], 2)
        self.assertEqual(wf['fields'][0], {'name': 'wlbht', 'show_name': '物料编号T',
                                           'value': '200054478'})
        self.assertEqual(wf['fields'][1]['value'], '1215')

    def test_flow_log(self):
        wf = self.c.get_workflow(12345)
        self.assertEqual(wf['node_count'], 2)
        self.assertEqual(wf['log'][0]['operator'], '宋营营')
        self.assertEqual(wf['log'][0]['type'], '批准')
        self.assertEqual(wf['log'][1]['node'], '归档')

    def test_passes_userid_to_second_call(self):
        self.c.get_workflow(12345)
        methods = [m for m, _ in self.c.calls]
        self.assertEqual(methods, ['getUserId', 'getWorkflowRequest'])
        self.assertEqual(self.c.calls[1][1][1], 2433)

    def test_missing_request_returns_none(self):
        c = FakeConnector({'getUserId': (200, USERID_RESPONSE),
                           'getWorkflowRequest': (200, '<x/>')})
        self.assertIsNone(c.get_workflow(999))


class TestUserIdAndStatus(unittest.TestCase):
    def test_get_user_id(self):
        c = FakeConnector({'getUserId': (200, USERID_RESPONSE)})
        self.assertEqual(c.get_user_id(), 2433)

    def test_get_user_id_bad_response(self):
        c = FakeConnector({'getUserId': (200, '<x/>')})
        self.assertIsNone(c.get_user_id())

    def test_test_ok(self):
        c = FakeConnector({'getUserId': (200, USERID_RESPONSE)})
        r = c.test()
        self.assertTrue(r['ok'])
        self.assertEqual(r['mode'], 'real')
        self.assertEqual(r['userid'], 2433)

    def test_test_without_base_url(self):
        c = oa_e9.OaE9Connector(config={})
        r = c.test()
        self.assertFalse(r['ok'])
        self.assertEqual(r['mode'], 'degraded')
        self.assertIn('baseUrl', r['warnings'][0])

    def test_test_http_error(self):
        c = FakeConnector({'getUserId': (500, 'boom')})
        r = c.test()
        self.assertFalse(r['ok'])
        self.assertIn('500', r['warnings'][0])


class TestApprovalDraft(unittest.TestCase):
    def setUp(self):
        self.c = FakeConnector({'getUserId': (200, USERID_RESPONSE),
                                'getWorkflowRequest': (200, SAMPLE)})

    def test_draft_is_executable_when_flow_exists(self):
        d = self.c.build_approval_draft(12345, '同意')
        self.assertTrue(d['executable'])
        self.assertEqual(d['requestId'], 12345)
        self.assertEqual(d['workflow']['current_node'], '归档')
        self.assertEqual(d['workflow']['creator'], '王丽华')

    def test_draft_never_claims_executed(self):
        d = self.c.build_approval_draft(12345, '同意')
        # 必须明说没在 OA 执行，不能谎报已提交
        self.assertIn('未在 OA 执行', d['execution_note'])

    def test_action_defaults_to_submit(self):
        d = self.c.build_approval_draft(12345, '')
        self.assertEqual(d['action'], 'submit')

    def test_draft_not_executable_without_flow(self):
        c = FakeConnector({'getUserId': (200, USERID_RESPONSE),
                           'getWorkflowRequest': (200, '<x/>')})
        d = c.build_approval_draft(1, 'x')
        self.assertFalse(d['executable'])
        self.assertTrue(d['missing'])


class TestConfig(unittest.TestCase):
    def test_env_overrides_file(self):
        import os
        old = {k: os.environ.get(k) for k in ('OA_BASE_URL', 'OA_LOGINID')}
        try:
            os.environ['OA_BASE_URL'] = 'http://env-host:8088'
            os.environ['OA_LOGINID'] = 'envuser'
            cfg = oa_e9.load_config()
            self.assertEqual(cfg['baseUrl'], 'http://env-host:8088')
            self.assertEqual(cfg['loginid'], 'envuser')
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


if __name__ == '__main__':
    unittest.main(verbosity=2)
