"""RSI 经验闭环测试：信号→候选→审批→生效→去重。

用临时 DB 隔离，避免测试间共享状态互相干扰。
"""
import sys, unittest, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import rsi  # noqa: E402


class TestRsi(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
        self._tmp.close()
        self._old_db = rsi.DB
        rsi.DB = Path(self._tmp.name)

    def tearDown(self):
        rsi.DB = self._old_db
        Path(self._tmp.name).unlink(missing_ok=True)

    def test_init_and_signals(self):
        rsi.init()
        s = rsi.signals()
        self.assertIn('signals', s)
        self.assertIn('active_rules', s)
        self.assertTrue(len(s['signals']) >= 3)

    def test_detect_creates_candidate(self):
        rsi.init()
        before = len(rsi.signals()['candidates'])
        r = rsi.detect()
        self.assertTrue(r.get('id'))
        self.assertTrue(r.get('rule'))
        after = len(rsi.signals()['candidates'])
        self.assertEqual(after, before + 1)

    def test_approve_and_dedup(self):
        rsi.init()
        r1 = rsi.detect()
        res = rsi.approve(r1['id'], approved_by='test')
        self.assertTrue(res)
        self.assertEqual(res['version'], 1)
        # 再审批一条同文本规则：active_rule_texts 按文本去重，仍只有 1 条
        r2 = rsi.detect()
        rsi.approve(r2['id'], approved_by='test')
        texts = rsi.active_rule_texts()
        self.assertEqual(len(texts), 1)  # 去重生效
        self.assertIn('存在替代料时把握度额外扣除 8% 缓冲', texts)

    def test_rollback(self):
        rsi.init()
        r = rsi.detect()
        res = rsi.approve(r['id'])
        self.assertTrue(rsi.rollback(res['id']))


if __name__ == '__main__':
    unittest.main()
