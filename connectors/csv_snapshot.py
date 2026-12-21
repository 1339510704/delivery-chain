import csv
from pathlib import Path
from .base import BaseConnector,ConnectorResult,ConnectorError
class CsvSnapshotConnector(BaseConnector):
 def test(self):
  p=Path(self.config.get('file',''))
  return ConnectorResult(p.exists(),{'path':str(p),'rows':sum(1 for _ in p.open(encoding='utf-8-sig'))-1 if p.exists() else 0},self.name,'file',freshness='snapshot',warnings=[] if p.exists() else ['CSV file not found']).to_dict()
 def call(self,capability,payload=None):
  p=Path(self.config.get('file',''))
  if not p.exists(): raise ConnectorError('CSV file not found: '+str(p))
  with p.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
  key=(payload or {}).get('order_id')
  if key: rows=[r for r in rows if r.get('order_id')==key]
  return ConnectorResult(True,rows,self.name,'file',freshness='snapshot').to_dict()
