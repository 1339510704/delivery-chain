import json,urllib.request,urllib.error
from .base import BaseConnector,ConnectorResult,ConnectorError
class RestConnector(BaseConnector):
 """Generic REST/OData read adapter. Writes are intentionally not implemented."""
 def _request(self,path,method='GET',payload=None):
  base=self.config.get('base_url','').rstrip('/'); url=base+'/'+path.lstrip('/')
  if not base: raise ConnectorError('base_url is not configured')
  headers={'Accept':'application/json'}; token=self.config.get('bearer_token')
  if token: headers['Authorization']='Bearer '+token
  if self.config.get('api_key'): headers[self.config.get('api_key_header','X-API-Key')]=self.config['api_key']
  data=None
  if payload is not None: headers['Content-Type']='application/json'; data=json.dumps(payload).encode()
  req=urllib.request.Request(url,data=data,headers=headers,method=method)
  with urllib.request.urlopen(req,timeout=int(self.config.get('timeout',10))) as r:
   raw=r.read(); return json.loads(raw) if raw else {}
 def test(self):
  try: data=self._request(self.config.get('health_path','')); return ConnectorResult(True,data,self.name,'real',freshness='live').to_dict()
  except Exception as e:return ConnectorResult(False,None,self.name,'degraded',warnings=[str(e)]).to_dict()
 def call(self,capability,payload=None):
  routes=self.config.get('routes',{}); path=routes.get(capability)
  if not path: raise ConnectorError('No route configured for '+capability)
  return ConnectorResult(True,self._request(path),self.name,'real',freshness='live').to_dict()
 def write(self,*a,**k): raise ConnectorError('Write operations are disabled; use approved target-system business APIs/workflows')
