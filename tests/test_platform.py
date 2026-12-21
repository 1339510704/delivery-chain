import sys,unittest,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'app'))
import server
class TestDeliveryChain(unittest.TestCase):
 def test_decision(self):
  d=server.delivery_decision({'qty':12000,'requested_date':'2027-01-15','material_status':'unknown','capacity_hours':8})
  self.assertIn(d['risk_level'],['低','中','高']);self.assertTrue(d['recommended_completion'])
 def test_capabilities(self): self.assertIn('aps.finite_schedule',server.capabilities())
 def test_connections(self): self.assertIn('ERP',server.connections())
 def test_agents(self): self.assertEqual(len(json.loads((ROOT/'agents/manifest.json').read_text(encoding='utf-8'))),8)
 def _mcp(self,payload):
  # MCP stdio 是 UTF-8 协议。必须显式指定 encoding，
  # 否则中文 Windows 上父进程会按 GBK 解码子进程的 UTF-8 输出而报错。
  p=subprocess.run([sys.executable,str(ROOT/'integrations/mcp_server.py')],
   input=payload.encode('utf-8'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
  return p.stdout.decode('utf-8','replace')
 def test_mcp_initialize(self):
  out=self._mcp('{"jsonrpc":"2.0","id":1,"method":"initialize"}\n')
  self.assertIn('deliverychain-mcp',out)
 def test_mcp_tools(self):
  out=self._mcp('{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n')
  self.assertIn('deliverychain_ask',out)
  self.assertIn('deliverychain_call_tool',out)
  self.assertIn('deliverychain_list_tools',out)
if __name__=='__main__':unittest.main()
