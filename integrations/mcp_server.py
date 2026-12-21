"""Minimal MCP stdio server (JSON-RPC) exposing safe DeliveryChain demo tools."""
import json,sys,datetime

# MCP stdio 协议要求 stdout 是 UTF-8。中文 Windows 默认 GBK，必须强制切到 UTF-8，
# 否则客户端按 UTF-8 解码会乱码甚至解析失败。
try:
 sys.stdout.reconfigure(encoding='utf-8')
 sys.stderr.reconfigure(encoding='utf-8')
except Exception:
 pass
TOOLS=[{"name":"deliverychain.health","description":"Check DeliveryChain service metadata","inputSchema":{"type":"object","properties":{}}},{"name":"deliverychain.evaluate_inquiry","description":"Evaluate a delivery inquiry using transparent demo rules","inputSchema":{"type":"object","properties":{"qty":{"type":"integer"},"requested_date":{"type":"string"},"material_status":{"type":"string","enum":["ready","unknown","shortage"]},"capacity_hours":{"type":"integer"}},"required":["qty","requested_date"]}},{"name":"deliverychain.capabilities","description":"List enterprise business capability contracts","inputSchema":{"type":"object","properties":{}}}]
def evaluate(a):
 from datetime import date,timedelta
 qty=int(a.get('qty',10000)); material=a.get('material_status','unknown'); cap=int(a.get('capacity_hours',8)); risk=(0 if material=='ready' else 25)+(25 if cap<6 else 0)+(15 if qty>15000 else 0)
 try:d=date.fromisoformat(a['requested_date'])
 except:d=date.today()+timedelta(days=10)
 days=2+qty//10000+(0 if material=='ready' else 2)+(0 if cap>=6 else 2)
 return {'recommended_completion':(d-timedelta(days=days)).isoformat(),'confidence':round(max(.45,min(.97,.96-risk/100)),2),'risk_level':'高' if risk>=40 else '中' if risk>=20 else '低','risk_score':risk,'assumptions':['本工具使用演示规则，不是生产APS排程','真实物料和产能状态需连接企业系统确认']}
def result(obj): print(json.dumps(obj,ensure_ascii=False),flush=True)
for line in sys.stdin:
 try:
  req=json.loads(line); m=req.get('method'); i=req.get('id'); params=req.get('params',{})
  if m=='initialize': r={'protocolVersion':'2024-11-05','capabilities':{'tools':{}},'serverInfo':{'name':'deliverychain-mcp','version':'1.0.0'}}
  elif m=='notifications/initialized': continue
  elif m=='ping':r={}
  elif m=='tools/list':r={'tools':TOOLS}
  elif m=='tools/call':
   name=params.get('name'); a=params.get('arguments',{})
   if name=='deliverychain.health': out={'ok':True,'mode':'demo','time':datetime.datetime.now().isoformat()}
   elif name=='deliverychain.evaluate_inquiry':out=evaluate(a)
   elif name=='deliverychain.capabilities':
     from pathlib import Path
     out=json.loads((Path(__file__).resolve().parents[1]/'config'/'capabilities.json').read_text(encoding='utf-8'))
   else: raise ValueError('unknown tool: '+str(name))
   r={'content':[{'type':'text','text':json.dumps(out,ensure_ascii=False)}]}
  else: raise ValueError('method not supported: '+str(m))
  if i is not None: result({'jsonrpc':'2.0','id':i,'result':r})
 except Exception as e:
  if 'req' in locals() and req.get('id') is not None: result({'jsonrpc':'2.0','id':req['id'],'error':{'code':-32603,'message':str(e)}})
