# -*- coding: utf-8 -*-
"""泛微 E9 OA 连接器：把 OA 操作封装成可被 Agent 调用的工具。

设计要点（跟 SAP 连接器保持一致）：
- 只连**测试机**，正式机需要在配置里显式声明，且默认只读
- 凭证只放本机 config/oa.json，代码零密码
- 只做只读查询 + 生成审批草稿；真提交需要显式授权
- 所有响应解析都不依赖具体命名空间前缀（E9 会返回 ns1:/soap: 等前缀，
  写死 `<out>` 的正则会漏，这是实测踩过的坑）

实测（oa-test.example.internal:8088）：
- getUserId      → testuser = 2433   ✓
- getWorkflowRequest → 需要有效 requestid，返回表单字段与流转日志
"""
from __future__ import annotations

import json
import re
import ssl
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / 'config' / 'oa.json'

NS = 'webservices.services.weaver.com.cn'


def load_config(path: str | Path | None = None) -> dict:
    """读 OA 配置。优先参数，其次 config/oa.json，再次环境变量。"""
    import os

    p = Path(path) if path else DEFAULT_CONFIG
    cfg: dict = {}
    if p.is_file():
        cfg = json.loads(p.read_text(encoding='utf-8'))
    for env, key in (('OA_BASE_URL', 'baseUrl'), ('OA_LOGINID', 'loginid'),
                     ('OA_PASSWORD', 'password')):
        v = os.environ.get(env)
        if v:
            cfg[key] = v
    return cfg


def _strip_ns(tag: str) -> str:
    return tag.split(':', 1)[1] if ':' in tag else tag


def _pick(text: str, tag: str) -> str:
    """按标签名取值，忽略命名空间前缀。"""
    m = re.search(rf'<(?:[\w.-]+:)?{re.escape(tag)}(?:\s[^>]*)?>(.*?)</(?:[\w.-]+:)?{re.escape(tag)}>',
                  text, re.S)
    return (m.group(1) or '').strip() if m else ''


def _pick_all(text: str, tag: str) -> list[str]:
    return [m.strip() for m in re.findall(
        rf'<(?:[\w.-]+:)?{re.escape(tag)}(?:\s[^>]*)?>(.*?)</(?:[\w.-]+:)?{re.escape(tag)}>',
        text, re.S)]


class OaE9Connector:
    """E9 WorkflowService SOAP 客户端（只读为主）。"""

    name = 'OA'
    source = 'OA_REAL'

    def __init__(self, config: dict | None = None, timeout: int = 40):
        # 注意用 is None 判断：传 {} 表示「明确不要配置」，
        # 用 `config or load_config()` 会把空字典当没传、反而去读配置文件（踩过）。
        cfg = load_config() if config is None else config
        self.base = str(cfg.get('baseUrl') or '').rstrip('/')
        self.loginid = str(cfg.get('loginid') or '')
        self.password = str(cfg.get('password') or '')
        self.timeout = int(cfg.get('timeout') or timeout)
        self.system_type = str(cfg.get('system_type') or 'test').lower()
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE

    # ---------- 底层 ----------
    @property
    def url(self) -> str:
        return self.base + '/services/WorkflowService'

    def _call(self, method: str, params: list) -> tuple[int, str]:
        inner = ''.join(f'<web:in{i}>{v}</web:in{i}>' for i, v in enumerate(params))
        body = (
            '<soapenv:Envelope '
            'xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
            f'xmlns:web="{NS}"><soapenv:Body><web:{method}>{inner}'
            f'</web:{method}></soapenv:Body></soapenv:Envelope>'
        )
        req = urllib.request.Request(
            self.url, data=body.encode('utf-8'), method='POST',
            headers={'Content-Type': 'text/xml;charset=UTF-8',
                     'SOAPAction': f'urn:weaver.workflow.webservices.WorkflowService.{method}'},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self.ctx) as resp:
                return resp.getcode(), resp.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode('utf-8', 'replace')
        except Exception as exc:  # 网络不可达
            return -1, f'{type(exc).__name__}: {exc}'

    # ---------- 业务 ----------
    def test(self) -> dict:
        """连通自检：不查业务数据，只确认服务可达 + 账号能被识别。"""
        if not self.base:
            return {'ok': False, 'mode': 'degraded', 'warnings': ['未配置 OA baseUrl（config/oa.json 或 OA_BASE_URL）']}
        sc, text = self._call('getUserId', ['loginid', self.loginid])
        if sc != 200:
            return {'ok': False, 'mode': 'degraded',
                    'warnings': [f'WorkflowService 返回 HTTP {sc}', text[:200]]}
        uid = _pick(text, 'out')
        ok = uid.isdigit() and int(uid) > 0
        return {
            'ok': ok, 'mode': 'real' if ok else 'degraded',
            'base': self.base, 'loginid': self.loginid,
            'userid': int(uid) if ok else None,
            'system_type': self.system_type,
            'warnings': [] if ok else [f'getUserId 未返回有效 userid: {text[:200]}'],
        }

    def get_user_id(self, loginid: str | None = None) -> int | None:
        sc, text = self._call('getUserId', ['loginid', loginid or self.loginid])
        if sc != 200:
            return None
        raw = _pick(text, 'out')
        if not raw.lstrip('-').isdigit():
            return None
        uid = int(raw)
        return uid if uid > 0 else None

    def get_workflow(self, requestid: int, userid: int | None = None) -> dict | None:
        """查单条流程详情：基本信息 + 表单字段 + 流转日志。

        字段名按 E9 实际返回写（实测 requestid=12345）：
          workflowName / workflowTypeName / creatorName / currentNodeName
          / createTime / lastOperatorName / lastOperateTime
          表单：fieldName + fieldShowName + fieldValue
          流转：nodeName + operatorName + operatorDept + operateDate/Time/Type + remark
        注意 creator 叫 creatorName 不是 creater，写错就取到空（踩过）。
        """
        uid = userid or self.get_user_id()
        if not uid:
            return None
        sc, text = self._call('getWorkflowRequest', [requestid, uid, -1])
        if sc != 200:
            return None
        rid = _pick(text, 'requestId')
        wfname = _pick(text, 'workflowName')
        if not rid and not wfname:
            return None

        # 表单字段：按 fieldName 块切，再取同块里的 fieldShowName / fieldValue
        fields = []
        names = _pick_all(text, 'fieldName')
        shows = _pick_all(text, 'fieldShowName')
        values = _pick_all(text, 'fieldValue')
        for i, fname in enumerate(names):
            if not fname:
                continue
            fields.append({
                'name': fname,
                'show_name': shows[i] if i < len(shows) else '',
                'value': values[i] if i < len(values) else '',
            })

        # 流转日志：nodeName 出现几次就有几个节点记录
        nodes = _pick_all(text, 'nodeName')
        ops = _pick_all(text, 'operatorName')
        depts = _pick_all(text, 'operatorDept')
        dates = _pick_all(text, 'operateDate')
        times = _pick_all(text, 'operateTime')
        types = _pick_all(text, 'operateType')
        remarks = _pick_all(text, 'remark')
        log = []
        for i, node in enumerate(nodes):
            if not node:
                continue
            log.append({
                'node': node,
                'operator': ops[i] if i < len(ops) else '',
                'dept': depts[i] if i < len(depts) else '',
                'date': dates[i] if i < len(dates) else '',
                'time': times[i] if i < len(times) else '',
                'type': types[i] if i < len(types) else '',
                'remark': remarks[i] if i < len(remarks) else '',
            })

        return {
            'requestId': rid or str(requestid),
            'requestName': _pick(text, 'requestName') or wfname,
            'workflowName': wfname,
            'workflowTypeName': _pick(text, 'workflowTypeName'),
            'workflowId': _pick(text, 'workflowId'),
            'creatorName': _pick(text, 'creatorName'),
            'creatorId': _pick(text, 'creatorId'),
            'createTime': _pick(text, 'createTime'),
            'currentNodeName': _pick(text, 'currentNodeName'),
            'currentNodeId': _pick(text, 'currentNodeId'),
            'lastOperatorName': _pick(text, 'lastOperatorName'),
            'lastOperateTime': _pick(text, 'lastOperateTime'),
            'status': _pick(text, 'status'),
            'fields': fields,
            'log': log,
            'field_count': len(fields),
            'node_count': len(log),
            'source': self.source,
        }

    def build_approval_draft(self, requestid: int, remark: str, action: str = 'submit') -> dict:
        """生成审批草稿（不提交）。真提交要显式授权，跟 SAP 写回单同一套边界。"""
        action = (action or 'submit').strip() or 'submit'
        remark = remark or ''
        uid = self.get_user_id()
        wf = self.get_workflow(requestid, uid) if uid else None
        executable = bool(uid and wf and wf.get('currentNodeName'))
        return {
            'action': action,
            'requestId': requestid,
            'remark': remark,
            'operator': self.loginid,
            'operator_uid': uid,
            'workflow': {
                'name': (wf or {}).get('requestName') or (wf or {}).get('workflowName', ''),
                'current_node': (wf or {}).get('currentNodeName', ''),
                'creator': (wf or {}).get('creatorName', ''),
            },
            'endpoint': self.url,
            'soap_method': 'submitRequest' if action == 'submit' else action,
            'executable': executable,
            'missing': [] if executable else ['流程不存在 / 无权限 / 当前节点不可审批'],
            'execution_note': (
                '本单由交付链生成，未在 OA 执行。审批动作需人工在 OA 确认，'
                '或由具备权限的账号调用上述接口执行。测试机默认不自动提交。'
            ),
            'source': self.source,
        }
