from dataclasses import dataclass,asdict
from datetime import datetime,timezone
@dataclass
class ConnectorResult:
 ok: bool
 data: object=None
 source: str='unknown'
 mode: str='real'
 fetched_at: str=''
 freshness: str='unknown'
 warnings: list=None
 def to_dict(self):
  d=asdict(self); d['fetched_at']=self.fetched_at or datetime.now(timezone.utc).isoformat(); d['warnings']=self.warnings or []; return d
class ConnectorError(RuntimeError): pass
class BaseConnector:
 def __init__(self,name,config=None): self.name=name; self.config=config or {}
 def test(self): raise NotImplementedError
 def call(self,capability,payload=None): raise NotImplementedError
