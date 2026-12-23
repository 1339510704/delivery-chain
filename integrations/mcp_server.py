"""DeliveryChain MCP server（stdio，JSON-RPC 2.0）。

把交付链的真能力暴露给 JiuwenSwarm 等 MCP 客户端。

设计原则：这里不重新实现任何业务逻辑，全部转发到正在运行的交付链工作台
（默认 http://127.0.0.1:8765）。这样 MCP 客户端拿到的结果和界面看到的
是同一套——同一份排程引擎、同一批 SAP/OA 工具、同一个把握度算法。
早先版本在这里用简化公式估算交期（days = 2 + qty//10000 ...），
和真实答复单对不上，已废弃。

工具只暴露 3 个，不是 12 个：
  deliverychain_ask         一句话问交期，走真 Agent 编排（意图→工具计划→执行→汇总）
  deliverychain_call_tool   直调 12 个真工具之一（名字和参数用 list_tools 查）
  deliverychain_list_tools  取工具目录（按需取，不预占上下文）

模型上下文里始终只有 3 个工具，工具再多也不涨。

图表怎么回
----------
MCP 协议支持 image 内容块，所以这里不只回文字：
  deliverychain_ask        除了答复单，附一张「全过程时间线」图
  deliverychain_call_tool  传 chart=true 时附 RCCP 负荷图和甘特图

图由工作台的 /api/chart/* 现画（app/charts.py），PNG 走 Pillow，
不需要额外服务，也不需要 matplotlib。画图失败只会少一张图，
结论照常返回——绝不因为配图把业务结果弄丢。
环境变量：
  DELIVERY_CHART_FORMAT  png（默认，兼容性最好）或 svg
  DELIVERY_CHART_OFF    设为 1 彻底关掉配图

运行：
  python integrations/mcp_server.py
环境变量：
  DELIVERY_BASE   工作台地址，默认 http://127.0.0.1:8765
  DELIVERY_TOKEN  预留，工作台开了鉴权时用
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import base64

# MCP stdio 协议要求 stdin/stdout 都是 UTF-8。中文 Windows 默认 GBK，
# 三个流都必须强制切到 UTF-8：stdout 编码错会乱码，stdin 解码错会把中文
# 拆成孤立代理项（\ud800 之类），转发时直接崩。
try:
    sys.stdin.reconfigure(encoding='utf-8', errors='replace')
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except Exception:
    pass

BASE = os.environ.get('DELIVERY_BASE', 'http://127.0.0.1:8765').rstrip('/')
TIMEOUT = float(os.environ.get('DELIVERY_TIMEOUT', '60'))
CHART_FORMAT = (os.environ.get('DELIVERY_CHART_FORMAT') or 'png').strip().lower()
CHART_OFF = os.environ.get('DELIVERY_CHART_OFF', '').strip() in ('1', 'true', 'yes')

TOOLS = [
    {
        'name': 'deliverychain_ask',
        'description': (
            '用一句中文问交期，返回可签字的交期答复单：最早/最可能/最晚三档日期、'
            '把握度及其构成、前提条件、数据来源（真实系统还是演示数据），以及'
            '本次实际调用了哪些工具、按什么顺序，并附一张全过程时间线图。'
            '示例：「新叶饮料 8 万只箱子下周三能交吗」'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'question': {'type': 'string', 'description': '业务员的原话，不用改写'},
                'actor': {'type': 'string', 'description': '谁在问，写进审计留痕，默认 mcp'},
            },
            'required': ['question'],
        },
    },
    {
        'name': 'deliverychain_call_tool',
        'description': (
            '直调交付链的一个具体工具。工具名和参数先用 deliverychain_list_tools 查。'
            '共 14 个：SAP 5 个（连通自检/生产订单/计划订单/净需求/真排程）、'
            'OA 4 个（连通自检/账号转 userid/查流程/生成审批草稿）、'
            '引擎 5 个（拆解把握度/演示订单/演示排程/插单三方案代价/负荷红线依据）。'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'name': {'type': 'string', 'description': '工具名，如 local_run_schedule'},
                'args': {'type': 'object', 'description': '工具参数，按 list_tools 返回的 schema 传'},
                'actor': {'type': 'string', 'description': '谁在调，写进审计，默认 mcp'},
                'chart': {'type': 'boolean',
                          'description': '设为 true 时额外返回配图（图片）：插单工具给三方案代价对比图，'
                                         '其他工具给 RCCP 负荷图和甘特图，默认 false'},
            },
            'required': ['name'],
        },
    },
    {
        'name': 'deliverychain_list_tools',
        'description': '列出交付链当前可用的全部工具及其参数说明，以及每个工具的运行模式（真实系统/演示数据/降级）。',
        'inputSchema': {'type': 'object', 'properties': {}},
    },
]


def _clean(v):
    """去掉孤立代理项（U+D800 到 U+DFFF 区间的单个码位）。某些客户端会把编码
    错误的字符串原样送进来，这类字符无法用 UTF-8 编码，会在转发前直接崩掉整个请求。"""
    if isinstance(v, str):
        return v.encode('utf-8', 'replace').decode('utf-8', 'replace')
    if isinstance(v, list):
        return [_clean(x) for x in v]
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    return v


def _http(method, path, payload=None):
    url = BASE + path
    data = None
    headers = {'Accept': 'application/json'}
    if payload is not None:
        # ensure_ascii=True：中文走 \\uXXXX 转义，避免传输层编码问题
        data = json.dumps(_clean(payload), ensure_ascii=True).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        raw = r.read().decode('utf-8', 'replace')
    try:
        return json.loads(raw)
    except Exception:
        return {'ok': False, 'raw': raw[:2000]}


def _http_raw(method, path, payload=None):
    """取原始字节（图片用），不走 JSON 解析。"""
    url = BASE + path
    data = None
    headers = {'Accept': '*/*'}
    if payload is not None:
        data = json.dumps(_clean(payload), ensure_ascii=True).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read(), r.headers.get('Content-Type', '')


def _image_block(path, payload=None):
    """取一张图，包成 MCP 的 image 内容块；拿不到就返回 None。

    这里所有的异常都要吞掉：配图是锦上添花，不能因为工作台没升级、
    或者某个图渲染失败，就让整个工具调用报错——结论比图重要。
    """
    if CHART_OFF:
        return None
    try:
        sep = '&' if '?' in path else '?'
        path = path + sep + 'format=' + CHART_FORMAT
        method = 'POST' if payload is not None else 'GET'
        raw, mime = _http_raw(method, path, payload)
        if not raw or not mime.lower().startswith('image/'):
            return None
        return {'type': 'image',
                'data': base64.b64encode(raw).decode('ascii'),
                'mimeType': mime.split(';')[0].strip(),
                '_url': BASE + path}
    except Exception:
        return None


def _offline_hint():
    return (
        '交付链工作台没在运行（%s 连不上）。先启动它再调这个工具：\n'
        '  Windows：双击 run_windows.bat\n'
        '  macOS/Linux：./run_mac_linux.sh\n'
        '  或手动：python app/server.py\n'
        '服务起来后默认地址 http://127.0.0.1:8765' % BASE
    )


def _wrap(fn):
    """把业务调用包成 MCP content，并统一处理连不上服务的情况。"""
    try:
        return fn()
    except urllib.error.URLError as e:
        return {'ok': False, 'error': 'service_unreachable', 'message': _offline_hint(), 'detail': str(e)}
    except Exception as e:
        return {'ok': False, 'error': type(e).__name__, 'message': str(e)}


def call_ask(a):
    q = (a.get('question') or '').strip()
    if not q:
        raise ValueError('question 不能为空')
    r = _http('POST', '/api/agent/run', {'question': q, 'actor': a.get('actor') or 'mcp'})
    # 附一个可直接点开的界面地址，方便人看甘特图和答复单
    r['ui_url'] = BASE + '/#promise'
    r['source'] = '交付链工作台 ' + BASE
    # 附一张「全过程时间线」图：问完一次就把 steps 回传，不重新跑一遍 Agent
    img = _image_block('/api/chart/flow', {
        'steps': r.get('steps') or [],
        'question': q,
        'intent_label': r.get('intent_label') or '',
        'total_ms': r.get('total_ms') or 0,
        'format': CHART_FORMAT,
    })
    if img:
        r['_images'] = [img]
    return r


def call_tool(a):
    name = a.get('name') or ''
    if not name:
        raise ValueError('name 不能为空')
    r = _http('POST', '/api/agent/tool',
              {'name': name, 'args': a.get('args') or {}, 'actor': a.get('actor') or 'mcp'})
    if a.get('chart'):
        args = a.get('args') or {}
        if name == 'engine_insert_scenarios':
            # 插单要回答的是「挤到了谁、花多少钱」，RCCP 和甘特答不了，
            # 换成三方案对比图。
            q = []
            if args.get('qty'):
                q.append('qty=%s' % int(args['qty']))
            if args.get('due'):
                q.append('due=%s' % args['due'])
            path = '/api/chart/insert' + (('?' + '&'.join(q)) if q else '')
            imgs = [b for b in (_image_block(path),) if b]
        else:
            imgs = [b for b in (_image_block('/api/chart/rccp'),
                                _image_block('/api/chart/gantt')) if b]
        if imgs:
            r['_images'] = imgs
    return r


def list_tools():
    r = _http('GET', '/api/agent/tools')
    r['ui_url'] = BASE + '/#agent'
    return r


HANDLERS = {
    'deliverychain_ask': lambda a: _wrap(lambda: call_ask(a)),
    'deliverychain_call_tool': lambda a: _wrap(lambda: call_tool(a)),
    'deliverychain_list_tools': lambda a: _wrap(list_tools),
}


def result(obj):
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = {}
        try:
            req = json.loads(line)
            method = req.get('method')
            rid = req.get('id')
            params = req.get('params') or {}

            if method == 'initialize':
                r = {
                    'protocolVersion': '2024-11-05',
                    'capabilities': {'tools': {}},
                    'serverInfo': {'name': 'deliverychain-mcp', 'version': '2.0.0'},
                }
            elif method in ('notifications/initialized', 'notifications/cancelled'):
                continue
            elif method == 'ping':
                r = {}
            elif method == 'tools/list':
                r = {'tools': TOOLS}
            elif method == 'tools/call':
                name = params.get('name')
                args = params.get('arguments') or {}
                h = HANDLERS.get(name)
                if h is None:
                    raise ValueError('unknown tool: %s' % name)
                out = h(args)
                images = out.pop('_images', None) or []
                # isError 只表示「这次调用本身没成功」：连不上工作台、抛异常、工具不存在。
                # 业务结论不理想（SAP 没配、Agent 降级到演示数据）不是调用失败——
                # 那是有效答复，标成错误会让客户端把结论和配图一起当成失败吞掉。
                # 业务层面的成败仍然写在文本里的 ok / error 字段，模型看得到。
                #
                # 图块之外再给一段纯文字链接：有些客户端（例如 WorkSwarm 用的
                # openjiuwen，include_image_content 默认 False）会把 image 块换成
                # 一句「[image content: image/png, N base64 chars]」占位符，图等于
                # 没送到。给个地址，至少能点开看。
                links = [u for u in (b.pop('_url', '') for b in images) if u]
                content = [{'type': 'text', 'text': json.dumps(out, ensure_ascii=False)}] + images
                if links:
                    content.append({
                        'type': 'text',
                        'text': '图表（客户端不显示内联图片时，直接打开这些地址）：\n' + '\n'.join(links),
                    })
                r = {'content': content, 'isError': bool(out.get('error'))}
            else:
                raise ValueError('method not supported: %s' % method)

            if rid is not None:
                result({'jsonrpc': '2.0', 'id': rid, 'result': r})
        except Exception as e:
            if req.get('id') is not None:
                result({'jsonrpc': '2.0', 'id': req['id'],
                        'error': {'code': -32603, 'message': str(e)}})


if __name__ == '__main__':
    main()
