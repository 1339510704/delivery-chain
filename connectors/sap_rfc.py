from .base import BaseConnector,ConnectorResult,ConnectorError
class SapRfcConnector(BaseConnector):
 """Optional RFC adapter. Requires licensed SAP NetWeaver RFC SDK and compatible PyRFC."""
 def _client(self):
  try: from pyrfc import Connection
  except Exception as e: raise ConnectorError('PyRFC is not installed or RFC SDK is unavailable: '+str(e))
  required=['ashost','sysnr','client','user','passwd']
  missing=[k for k in required if not self.config.get(k)]
  if missing: raise ConnectorError('Missing SAP RFC settings: '+','.join(missing))
  return Connection(**{k:self.config[k] for k in required},lang=self.config.get('lang','ZH'))
 def test(self):
  try:
   c=self._client(); info=c.call('RFC_SYSTEM_INFO'); c.close(); return ConnectorResult(True,info,self.name,'real',freshness='live').to_dict()
  except Exception as e:return ConnectorResult(False,None,self.name,'degraded',warnings=[str(e)]).to_dict()
 def call(self,function_name,parameters=None):
  if not self.config.get('allowed_functions') or function_name not in self.config['allowed_functions']:
   raise ConnectorError('RFC function is not allowlisted')
  c=self._client()
  try:return ConnectorResult(True,c.call(function_name,**(parameters or {})),self.name,'real',freshness='live').to_dict()
  finally:c.close()
