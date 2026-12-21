import sqlite3
from .base import BaseConnector,ConnectorResult,ConnectorError
class SqliteReadonlyConnector(BaseConnector):
 """SQLite example for read-only views. Production SQL Server/Oracle/PostgreSQL need approved drivers."""
 def _connect(self):
  path=self.config.get('database')
  if not path: raise ConnectorError('database path not configured')
  return sqlite3.connect('file:'+path+'?mode=ro',uri=True)
 def test(self):
  try:
   c=self._connect(); c.execute('select 1').fetchone(); c.close(); return ConnectorResult(True,{'readonly':True},self.name,'real',freshness='live').to_dict()
  except Exception as e:return ConnectorResult(False,None,self.name,'degraded',warnings=[str(e)]).to_dict()
 def query(self,sql,params=()):
  q=sql.strip().lower()
  if not (q.startswith('select ') or q.startswith('with ')): raise ConnectorError('Only SELECT/CTE queries are allowed')
  if any(x in q for x in ['insert ','update ','delete ','drop ','alter ','attach ','pragma ']): raise ConnectorError('Unsafe SQL is blocked')
  c=self._connect(); c.row_factory=sqlite3.Row
  try:return [dict(x) for x in c.execute(sql,params).fetchall()]
  finally:c.close()
