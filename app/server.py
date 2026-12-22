#!/usr/bin/env python3
"""DeliveryChain: local-first delivery decision & orchestration demo."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs
import sys
import json, csv, sqlite3, os, urllib.request, urllib.error, threading, time, uuid
ROOT=Path(__file__).resolve().parents[1]; DATA=ROOT/'data'; WEB=ROOT/'web'; CONFIG=ROOT/'config'
sys.path.insert(0, str(ROOT))
DB=DATA/'delivery.db'; LOCK=threading.Lock()
import task_engine, event_watcher  # V2：长期任务引擎 + 主动事件机制
# V3：Agent 编排层 + 工具注册表。SAP/OA 的能力都从这里以「工具」形式提供，
# 端点不再直接 import 业务模块，换系统只换工具实现。
import tool_registry, agent_runtime

def db():
 c=sqlite3.connect(DB); c.row_factory=sqlite3.Row
 c.execute('''CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, customer TEXT, product TEXT, qty INTEGER, requested_date TEXT, promised_date TEXT, status TEXT, risk TEXT, confidence REAL, notes TEXT, created_at TEXT)''')
 c.execute('''CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT, event TEXT, detail TEXT, source TEXT, created_at TEXT)''')
 c.execute('''CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT, detail TEXT, created_at TEXT)''')
 c.commit(); return c

def now(): return time.strftime('%Y-%m-%d %H:%M:%S')
def audit(c,a,d): c.execute('INSERT INTO audit(action,detail,created_at) VALUES(?,?,?)',(a,d,now())); c.commit()
def seed():
 c=db(); n=c.execute('select count(*) n from orders').fetchone()['n']
 if not n:
  samples=[('ORD-26001','华东包装客户','涂布白面牛卡 200g',12000,'2027-01-12','2027-01-10','生产中','中',0.86,'关键原料已齐套，待连退产能确认'),('ORD-26002','新锐食品包装','白面牛卡 140g',8000,'2027-01-08','2027-01-09','待排产','高',0.62,'关键纸种库存不足，需采购确认'),('ORD-26003','远航日化','灰底白板 350g',16000,'2027-01-18','2027-01-16','采购中','低',0.94,'供应商已确认到料日期')]
  for x in samples:
   c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?,?,?)',(*x,now()))
   c.execute('INSERT INTO events(order_id,event,detail,source,created_at) VALUES(?,?,?,?,?)',(x[0],'订单导入','演示订单初始化','DEMO',now()))
  c.commit()
 c.close()

def read_json(p,default):
 try:return json.loads(p.read_text(encoding='utf-8'))
 except:return default

def capabilities(): return read_json(CONFIG/'capabilities.json',{})
def connections(): return read_json(CONFIG/'connections.json',{})

def delivery_decision(payload):
 qty=int(payload.get('qty',10000)); requested=payload.get('requested_date','2027-01-15'); material=payload.get('material_status','unknown'); capacity=int(payload.get('capacity_hours',8)); risk=0
 reasons=[]
 if material!='ready': risk+=25; reasons.append('物料齐套状态尚未被真实系统确认')
 if capacity<6: risk+=25; reasons.append('关键资源可用工时偏低')
 if qty>15000: risk+=15; reasons.append('订单数量较大，需校验拆批与设备能力')
 confidence=max(.45,min(.97, .96-risk/100))
 from datetime import date,timedelta
 try: base=date.fromisoformat(requested)
 except: base=date(2027,1,15)
 days=2+(qty//10000)+(0 if material=='ready' else 2)+(0 if capacity>=6 else 2)
 suggested=(base-timedelta(days=days)).isoformat()
 return {'recommended_completion':suggested,'requested_date':requested,'confidence':round(confidence,2),'risk_level':'高' if risk>=40 else '中' if risk>=20 else '低','risk_score':risk,'reasons':reasons or ['演示规则未发现显著风险'],'assumptions':['本结果为演示规则计算，不是实际APS有限产能排程结果','物料、产能数据需连接ERP/MRP/APS后替换'],'alternatives':[{'name':'常规排产','date':suggested,'cost':'常规成本','tradeoff':'保持正常节奏'},{'name':'加班/优先排产','date':(base-timedelta(days=max(1,days-1))).isoformat(),'cost':'加班成本上升','tradeoff':'需审批并确认设备/人员'},{'name':'拆批交付','date':(base-timedelta(days=max(1,days-2))).isoformat(),'cost':'物流与切换成本上升','tradeoff':'需客户接受分批'}]}

def create_order(p):
 oid=p.get('id') or ('ORD-'+uuid.uuid4().hex[:8].upper()); c=db()
 c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?,?,?)',(oid,p.get('customer','未命名客户'),p.get('product','未指定产品'),int(p.get('qty',0)),p.get('requested_date',''),p.get('promised_date',p.get('requested_date','')),'待评估','中',0.7,p.get('notes',''),now()))
 c.execute('INSERT INTO events(order_id,event,detail,source,created_at) VALUES(?,?,?,?,?)',(oid,'创建订单','通过交付链工作台创建','LOCAL',now())); audit(c,'order.create',oid); c.commit(); c.close(); return oid

def _chart_spec(kind, order_id='', iters=200, qty=80000, due=''):
    """把引擎结论变成一张图的绘制指令。

    数据口径和工具调用完全一致：同一份 data/*.csv、同一个 engine/。
    图本身在 charts.py 里画，这里只负责喂数据。
    """
    from datetime import date
    from engine import model as M, rough, optimizer
    try:
        from app import charts as C
    except Exception:
        import charts as C

    data = ROOT/'data'
    orders = M.load_orders(str(data/'orders.csv'))
    resources = M.load_resources(str(data/'resources.csv'))
    routing = M.load_routing(str(data/'routing.csv'))
    ops = M.build_ops(orders, routing)
    ws = date(2026, 11, 16)          # 演示基准周，和工具调用一致
    names = {c: r.name for c, r in resources.items()}

    if kind == 'insert':
        # 插单代价图：把同一张插单按三种方式各真排一遍，画「挤谁、花多少」
        from engine import scenarios as SC
        req = {'id': 'INSERT-CHART', 'qty': int(qty), 'due': due or ws.isoformat(),
               'priority': 9}
        return C.chart_for_insert(SC.evaluate(orders, resources, routing, ws, req))

    if kind == 'rccp':
        target = next((o for o in orders if str(o.id) == str(order_id)), None) or orders[0]
        window, ratios = rough.feasible_window(target, orders, ops, resources, ws)
        return C.chart_for_rccp(
            ratios, names=names,
            week_label='%s 那一周　目标单 %s（%s，%s 只）'
                       % (window.isoformat(), target.id, target.customer, target.qty))

    if kind == 'gantt':
        opt = optimizer.optimize(orders, ops, resources, ws,
                                 horizon_days=10, iters=int(iters), routing=routing)
        mt = opt['metrics']
        nb = sum(1 for r in resources.values() if r.bottleneck)
        return C.chart_for_gantt(
            opt['machines'], week_start=ws,
            subtitle='%d 张单 / %d 台瓶颈机台　成本 %s　换型 %d 分钟　准时率 %.0f%%'
                     % (mt['orders_scheduled'], nb, mt['cost'],
                        mt['setup_minutes'], mt['on_time_rate'] * 100))

    raise ValueError('unknown chart: %s' % kind)


class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a): pass
 def send(self,code,obj,ctype='application/json; charset=utf-8'):
  b=obj if isinstance(obj,bytes) else (json.dumps(obj,ensure_ascii=False).encode() if ctype.startswith('application/json') else str(obj).encode())
  self.send_response(code); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(b))); self.send_header('Access-Control-Allow-Origin','*'); self.send_header('Access-Control-Allow-Headers','Content-Type,Authorization'); self.send_header('Access-Control-Allow-Methods','GET,POST,OPTIONS'); self.end_headers(); self.wfile.write(b)
 def body(self):
  n=int(self.headers.get('Content-Length',0)); return json.loads(self.rfile.read(n) or b'{}')
 def qs(self,name,default=''):
  q=self.path.split('?',1)[1] if '?' in self.path else ''
  return (parse_qs(q).get(name) or [default])[0]
 def do_OPTIONS(self): self.send(200,{})
 def do_GET(self):
  p=self.path.split('?')[0]
  if p=='/favicon.ico': return self.send(204,b'')
  if p=='/' or p=='/index.html': return self.send(200,(WEB/'index.html').read_bytes(),'text/html; charset=utf-8')
  if p in ('/viz','/viz.html'): return self.send(200,(WEB/'viz.html').read_bytes(),'text/html; charset=utf-8')
  if p.startswith('/static/'): 
   f=WEB/p.split('/static/',1)[1]
   if f.exists(): return self.send(200,f.read_bytes(),'text/css; charset=utf-8' if f.suffix=='.css' else 'application/javascript')
  if p=='/api/health': return self.send(200,{'ok':True,'app':'DeliveryChain','mode':'local-demo','time':now()})
  if p in ('/api/chart/rccp','/api/chart/gantt','/api/chart/insert'):
   # 浏览器直接打开就能看图：/api/chart/rccp?format=svg
   try:
    from app import charts as _C
   except Exception:
    import charts as _C
   try:
    spec=_chart_spec(p.rsplit('/',1)[1], order_id=self.qs('order_id',''),
                     iters=int(self.qs('iters','200')),
                     qty=int(self.qs('qty','80000') or 80000),
                     due=self.qs('due',''))
    data,mime=_C.render(spec, self.qs('format','svg'), scale=float(self.qs('scale','2')))
    return self.send(200, data, mime)
   except Exception as e:
    return self.send(500, {'ok':False,'error':'%s: %s'%(type(e).__name__,e)})
  if p=='/api/orders':
   c=db(); rows=[dict(x) for x in c.execute('select * from orders order by created_at desc')]; c.close(); return self.send(200,rows)
  if p.startswith('/api/orders/'):
   oid=p.rsplit('/',1)[1]; c=db(); row=c.execute('select * from orders where id=?',(oid,)).fetchone(); ev=[dict(x) for x in c.execute('select * from events where order_id=? order by id desc',(oid,))]; c.close(); return self.send(200,{'order':dict(row) if row else None,'events':ev})
  if p=='/api/connections': return self.send(200,connections())
  if p=='/api/sap/status':
   try:
    from connectors.sap_adt import SapAdtConnector
    return self.send(200,SapAdtConnector().test())
   except Exception as e:
    return self.send(200,{'ok':False,'mode':'degraded','warnings':[str(e)]})
  if p=='/api/ojw/status':
   try:
    import ojw_bridge
    return self.send(200,{'catalog':ojw_bridge.catalog(),'real_count':ojw_bridge.real_count(),
                          'calls':ojw_bridge.call_log(20)})
   except Exception as e:
    return self.send(200,{'error':str(e),'real_count':0,'catalog':[]})
  if p=='/api/sap/orders':
   try:
    import sap_pipeline
    return self.send(200,{'source':'SAP_REAL','note':'销售订单仅做ATP承诺，不用于排产','orders':sap_pipeline.fetch_sap_orders(10)})
   except Exception as e:
    return self.send(200,{'source':'SAP_REAL','error':str(e),'orders':[]})
  if p=='/api/sap/production':
   # 改成走 Agent 工具层，不再直接 import 业务模块：
   # 换系统只换工具实现，端点不用动。
   try:
    po=tool_registry.invoke('sap_query_production_orders',{'limit':10})
    pl=tool_registry.invoke('sap_query_planned_orders',{'limit':10})
    nr=tool_registry.invoke('sap_query_net_requirements',{'limit':10})
    return self.send(200,{
     'source':'SAP_REAL','via':'agent_tool',
     'production_orders':(po.get('result') or {}).get('rows') or [],
     'planned_orders':(pl.get('result') or {}).get('rows') or [],
     'net_requirements':(nr.get('result') or {}).get('rows') or [],
     'tool_modes':{'production_orders':po.get('mode'),'planned_orders':pl.get('mode'),
                   'net_requirements':nr.get('mode')}})
   except Exception as e:
    return self.send(200,{'source':'SAP_REAL','via':'agent_tool','error':str(e),'production_orders':[]})
  if p=='/api/agent/capabilities':
   try:
    return self.send(200,agent_runtime.capabilities())
   except Exception as e:
    return self.send(500,{'error':str(e)})
  if p=='/api/agent/tools':
   try:
    return self.send(200,{'tools':tool_registry.catalog(),'stats':tool_registry.stats()})
   except Exception as e:
    return self.send(500,{'error':str(e)})
  if p=='/api/agent/calls':
   try:
    return self.send(200,{'calls':tool_registry.call_log(int(self.qs('limit') or 30))})
   except Exception as e:
    return self.send(500,{'error':str(e)})
  if p=='/api/oa/status':
   try:
    r=tool_registry.invoke('oa_check_connection',{})
    return self.send(200,dict(r.get('result') or {},tool_mode=r.get('mode')))
   except Exception as e:
    return self.send(200,{'ok':False,'error':str(e)})
  if p=='/api/oa/workflow':
   try:
    rid=int(self.qs('requestid') or 0)
    if not rid: return self.send(400,{'ok':False,'message':'缺少 requestid'})
    r=tool_registry.invoke('oa_get_workflow',{'requestid':rid})
    return self.send(200,dict(r.get('result') or {},tool_mode=r.get('mode')))
   except Exception as e:
    return self.send(200,{'ok':False,'error':str(e)})
  if p=='/api/rsi':
   try:
    import rsi
    rsi.init()
    return self.send(200,rsi.signals())
   except Exception as e:
    return self.send(200,{'error':str(e)})
  if p=='/api/capabilities': return self.send(200,capabilities())
  if p=='/api/audit':
   c=db(); rows=[dict(x) for x in c.execute('select * from audit order by id desc limit 100')]; c.close(); return self.send(200,rows)
  if p=='/api/tasks':
   try:
    return self.send(200,task_engine.list_tasks(status=self.qs('status') or None,limit=int(self.qs('limit') or 50)))
   except Exception as e:
    return self.send(200,{'tasks':[],'stats':{},'error':str(e)})
  if p.startswith('/api/tasks/'):
   tid=p.rsplit('/',1)[1]
   try:
    t=task_engine.get_task(tid)
    return self.send(200,t) if t else self.send(404,{'error':'任务不存在','id':tid})
   except Exception as e:
    return self.send(500,{'error':str(e)})
  if p=='/api/events':
   try:
    return self.send(200,event_watcher.list_events(limit=int(self.qs('limit') or 50),etype=self.qs('type') or None))
   except Exception as e:
    return self.send(200,{'events':[],'error':str(e)})
  if p=='/api/closure/changes':
   try:
    import business_closure as BC
    return self.send(200,BC.list_changes(limit=int(self.qs('limit') or 50),status=self.qs('status') or None))
   except Exception as e:
    return self.send(200,{'changes':[],'stats':{},'error':str(e)})
  if p.startswith('/api/closure/change/'):
   try:
    import business_closure as BC
    cid=p.rsplit('/',1)[1]; d=BC.get_change(cid)
    return self.send(200,d) if d else self.send(404,{'error':'变更单不存在','id':cid})
   except Exception as e:
    return self.send(500,{'error':str(e)})
  if p=='/api/agents': return self.send(200,read_json(ROOT/'agents/manifest.json',[]))
  return self.send(404,{'error':'not_found'})
 def do_POST(self):
  p=self.path.split('?')[0]; x=self.body()
  if p=='/api/decision': return self.send(200,delivery_decision(x))
  if p=='/api/sap/schedule':
   try:
    import production_pipeline as PP
    return self.send(200,PP.schedule_production(x, iters=int(x.get('iters',300))))
   except Exception as e:
    return self.send(200,{'ok':False,'error':str(e)})
  if p=='/api/rsi/detect':
   try:
    import rsi
    return self.send(200,rsi.detect())
   except Exception as e:
    return self.send(200,{'error':str(e)})
  if p=='/api/rsi/approve':
   try:
    import rsi
    r = rsi.approve(x.get('id'), x.get('approved_by','human'))
    return self.send(200,r or {'error':'候选不存在'})
   except Exception as e:
    return self.send(200,{'error':str(e)})
  if p=='/api/rsi/rollback':
   try:
    import rsi
    return self.send(200,{'ok':rsi.rollback(x.get('id'))})
   except Exception as e:
    return self.send(200,{'error':str(e)})
  if p=='/api/ojw/probe':
    try:
     import ojw_bridge
     return self.send(200,ojw_bridge.probe(x.get('component','')))
    except Exception as e:
     return self.send(200,{'ok':False,'error':str(e)})
  if p=='/api/ojw/memory':
    try:
     import ojw_bridge
     text=x.get('text','')
     if not text: return self.send(400,{'ok':False,'message':'请输入记忆内容'})
     added=ojw_bridge.memory_add(text,x.get('tags'))
     hits=ojw_bridge.memory_search(x.get('query',text),x.get('top_k',3))
     return self.send(200,{'ok':bool(added),'hits':hits})
    except Exception as e:
     return self.send(200,{'ok':False,'error':str(e)})
  if p=='/api/orders':
   oid=create_order(x); return self.send(201,{'id':oid})
  if p=='/api/tasks':
   try:
    tid=task_engine.create_task(x.get('title') or '手动创建的任务',x.get('kind') or 'manual',x.get('payload') or {},source='manual')
    r=task_engine.resume(tid,approver='human')
    return self.send(201,r or {'id':tid})
   except Exception as e:
    return self.send(400,{'ok':False,'message':str(e)})
  if p.startswith('/api/tasks/') and p.endswith('/resume'):
   tid=p.split('/')[-2]
   try:
    r=task_engine.resume(tid,approver=x.get('approver') or 'human')
    return self.send(200,r) if r else self.send(404,{'ok':False,'message':'任务不存在','id':tid})
   except Exception as e:
    return self.send(400,{'ok':False,'message':str(e)})
  if p=='/api/events/scan':
   try:
    out=event_watcher.scan('manual')
    if x.get('demo'): out['demo']=event_watcher.trigger_demo_event(reset=bool(x.get('demo_reset')))
    return self.send(200,out)
   except Exception as e:
    return self.send(500,{'ok':False,'error':str(e)})
  if p.startswith('/api/orders/') and p.endswith('/event'):
   oid=p.split('/')[-2]; c=db(); c.execute('INSERT INTO events(order_id,event,detail,source,created_at) VALUES(?,?,?,?,?)',(oid,x.get('event','状态更新'),x.get('detail',''),x.get('source','MANUAL'),now()));
   if x.get('status'): c.execute('update orders set status=?,risk=? where id=?',(x['status'],x.get('risk','中'),oid))
   audit(c,'order.event',oid+':'+x.get('event','')); c.commit(); c.close(); return self.send(200,{'ok':True})
  if p=='/api/connections/test':
   name=x.get('name',''); cfg=connections().get(name)
   if not cfg:return self.send(404,{'ok':False,'message':'连接器不存在'})
   # mock and CSV are locally testable; remote adapters require endpoint and credentials
   if cfg.get('mode')=='mock': return self.send(200,{'ok':True,'message':'Mock连接正常：演示数据可用','mode':'mock'})
   if cfg.get('mode')=='csv': return self.send(200,{'ok':True,'message':'CSV连接器已就绪，请在配置文件指定文件路径','mode':'csv'})
   return self.send(200,{'ok':False,'message':'连接配置模板已存在；需要真实endpoint、账号/令牌及网络可达后才能验证','mode':cfg.get('mode','unconfigured')})
  if p=='/api/config/model':
   (CONFIG/'model.json').write_text(json.dumps({k:x.get(k,'') for k in ('api_base','model','api_key')},ensure_ascii=False,indent=2),encoding='utf-8'); return self.send(200,{'ok':True})
  if p=='/api/feishu/test':
   cfg=read_json(CONFIG/'feishu.json',{}); url=cfg.get('webhook_url') or x.get('webhook_url')
   if not url:return self.send(400,{'ok':False,'message':'请在设置中填写飞书自定义机器人Webhook'})
   try:
    req=urllib.request.Request(url,data=json.dumps({'msg_type':'text','content':{'text':'交付链连接测试：飞书通知通道已连通。'}},ensure_ascii=False).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=8) as r: return self.send(200,{'ok':True,'response':r.read().decode(errors='ignore')})
   except Exception as e:return self.send(200,{'ok':False,'message':str(e)})
  if p=='/api/chat':
   cfg=read_json(CONFIG/'model.json',{}); key=cfg.get('api_key') or x.get('api_key'); base=(cfg.get('api_base') or x.get('api_base') or '').rstrip('/'); model=cfg.get('model') or x.get('model')
   if not (key and base and model): return self.send(400,{'error':'尚未配置模型API。请到设置页填写兼容OpenAI的API地址、模型名和密钥。'})
   try:
    payload={'model':model,'messages':[{'role':'system','content':'你是交付链业务助手。回答必须区分已知事实、推断和模拟数据；不得伪造企业系统已连接。'}, {'role':'user','content':x.get('message','')} ]}
    req=urllib.request.Request(base+'/chat/completions',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+key})
    with urllib.request.urlopen(req,timeout=45) as r: data=json.loads(r.read()); return self.send(200,{'reply':data['choices'][0]['message']['content']})
   except Exception as e:return self.send(502,{'error':'模型调用失败：'+str(e)})
  if p=='/api/chart/flow':
   # 输入就是 /api/agent/run 的返回，不重新跑一遍 Agent：
   # MCP 那边问完一次把 steps 回传过来，图和数据一定对得上，也不会有并发抢状态的问题。
   try:
    from app import charts as _C
   except Exception:
    import charts as _C
   try:
    spec=_C.chart_for_flow(x.get('steps') or [], question=x.get('question',''),
                           intent_label=x.get('intent_label',''),
                           total_ms=x.get('total_ms') or 0)
    data,mime=_C.render(spec, x.get('format','png'), scale=float(x.get('scale',2)))
    return self.send(200, data, mime)
   except Exception as e:
    return self.send(500, {'ok':False,'error':'%s: %s'%(type(e).__name__,e)})
  if p=='/api/closure/plan':
   try:
    import business_closure as BC
    act=x.get('action') or 'production_order_reschedule'
    order=x.get('order_no') or x.get('order') or ''
    if not order: return self.send(400,{'ok':False,'message':'缺少 order_no'})
    return self.send(201,BC.plan(act,order,x.get('payload') or {},note=x.get('note') or ''))
   except Exception as e:
    return self.send(400,{'ok':False,'message':str(e)})
  if p=='/api/closure/apply':
   try:
    import business_closure as BC
    r=BC.apply(x.get('change_id') or '',actor=x.get('actor') or 'human')
    return self.send(200,r) if r.get('ok') else self.send(400,r)
   except Exception as e:
    return self.send(400,{'ok':False,'message':str(e)})
  if p=='/api/closure/rollback':
   try:
    import business_closure as BC
    r=BC.rollback(x.get('change_id') or '',actor=x.get('actor') or 'human')
    return self.send(200,r) if r.get('ok') else self.send(400,r)
   except Exception as e:
    return self.send(400,{'ok':False,'message':str(e)})
  if p=='/api/agent/run':
   # Agent 编排：一句话进来，它自己决定调哪些 SAP/OA 工具，真执行再汇总
   try:
    q=(x.get('question') or x.get('message') or '').strip()
    if not q: return self.send(400,{'ok':False,'message':'缺少 question'})
    r=agent_runtime.run(q, actor=x.get('actor') or 'ui')
    return self.send(200,r)
   except Exception as e:
    return self.send(500,{'ok':False,'error':str(e)})
  if p=='/api/agent/tool':
   # 手动调一个工具（界面上「直接点某个能力」时用）
   try:
    name=x.get('name') or ''
    r=tool_registry.invoke(name, x.get('args') or {}, actor=x.get('actor') or 'ui')
    return self.send(200,r) if r.get('ok') or r.get('mode')=='rejected' else self.send(400,r)
   except Exception as e:
    return self.send(400,{'ok':False,'message':str(e)})
  return self.send(404,{'error':'not_found'})

if __name__=='__main__':
 seed()
 # V2：任务引擎初始化 + 断点恢复 + 事件扫描线程（DELIVERY_NO_WATCHER=1 可关掉扫描）
 try:
  task_engine.init(); event_watcher.init(); rec=task_engine.recover(); task_engine.seed_demo()
  print(f"任务引擎就绪：{task_engine.DB}，恢复未完成任务 {rec['recovered']} 个",flush=True)
  if os.environ.get('DELIVERY_NO_WATCHER') not in ('1','true','yes'):
   w=event_watcher.start(); print(f"事件扫描：每 {w.get('interval')} 秒一轮（启动时先扫一轮）",flush=True)
 except Exception as e:
  print('任务引擎/事件扫描初始化失败（不影响原有端点）：%s' % e,flush=True)
 # V3：openJiuwen 工具绑定放后台线程。导入 SDK 要 20 秒上下，
 # 放启动路径上会让 `python app/server.py` 卡半分钟。工具先走本地函数实现
 # （结果一致），绑好后自动切成 ToolCard 通道，/api/agent/capabilities 如实报状态。
 tool_registry.warm_sdk_async()
 host=os.environ.get('DELIVERY_HOST','127.0.0.1'); port=int(os.environ.get('DELIVERY_PORT','8765')); print(f'DeliveryChain running: http://{host}:{port}'); ThreadingHTTPServer((host,port),Handler).serve_forever()
