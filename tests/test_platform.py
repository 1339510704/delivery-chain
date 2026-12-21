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
 def test_mcp_initialize(self):
  p=subprocess.run([sys.executable,str(ROOT/'integrations/mcp_server.py')],input='{"jsonrpc":"2.0","id":1,"method":"initialize"}\n',text=True,capture_output=True,timeout=5)
  self.assertIn('deliverychain-mcp',p.stdout)
 def test_mcp_tools(self):
  p=subprocess.run([sys.executable,str(ROOT/'integrations/mcp_server.py')],input='{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n',text=True,capture_output=True,timeout=5)
  self.assertIn('deliverychain.evaluate_inquiry',p.stdout)
if __name__=='__main__':unittest.main()
