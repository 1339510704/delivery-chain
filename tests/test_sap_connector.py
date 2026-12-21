"""SAP 连接器单元测试：不连真实 SAP，用假配置验证边界与降级行为。"""
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from connectors.sap_adt import SapAdtConnector, load_config  # noqa: E402
from connectors.base import ConnectorError  # noqa: E402


class TestSapConnector(unittest.TestCase):
    def test_load_config_from_env(self):
        import os
        os.environ['SAP_ASHOST'] = '10.0.0.9'
        os.environ['SAP_CLIENT'] = '300'
        cfg = load_config()
        self.assertEqual(cfg['ashost'], '10.0.0.9')
        self.assertEqual(cfg['client'], '300')
        del os.environ['SAP_ASHOST']
        del os.environ['SAP_CLIENT']

    def test_missing_host_degrades(self):
        """没有 ashost 时 test() 必须降级，不能伪装成功。"""
        c = SapAdtConnector(config={'user': 'x', 'password': 'y'})
        r = c.test()
        self.assertFalse(r['ok'])
        self.assertEqual(r['mode'], 'degraded')
        self.assertTrue(r['warnings'])

    def test_conn_args_no_ssl_and_uppercase_user(self):
        c = SapAdtConnector(config={'ashost': 'h', 'port': '8000', 'ssl': 'no',
                                    'user': 'testuser', 'password': 'p'})
        args = c._conn_args()
        self.assertIn('--no-ssl', args)
        self.assertIn('TESTUSER', args)  # 用户名必须大写
        self.assertIn('8000', args)
        c2 = SapAdtConnector(config={'ashost': 'h', 'port': '44300', 'ssl': 'yes',
                                     'user': 'TESTUSER', 'password': 'p'})
        self.assertNotIn('--no-ssl', c2._conn_args())
        self.assertIn('44300', c2._conn_args())

    def test_allowlist_blocks_unknown_capability(self):
        c = SapAdtConnector(config={'ashost': 'h', 'routes': {}, 'allowed_tables': ['mara']})
        with self.assertRaises(ConnectorError):
            c.call('erp.secret.write', {})


if __name__ == '__main__':
    unittest.main()
