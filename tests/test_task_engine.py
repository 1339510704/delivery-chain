# -*- coding: utf-8 -*-
"""长期任务引擎 + 主动事件机制测试。

全部用临时目录里的 SQLite 隔离，不读项目真实 data/，也不起 HTTP 服务。
覆盖：任务创建、状态流转、断点恢复、事件触发与去重。
"""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import task_engine  # noqa: E402
import event_watcher  # noqa: E402


class TaskEngineTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self._saved = (task_engine.DB, event_watcher.DB, event_watcher.DELIVERY_DB,
                       event_watcher.ORDERS_CSV, event_watcher.RESOURCES_CSV)
        task_engine.DB = self.dir / 'tasks.db'
        event_watcher.DB = self.dir / 'events.db'
        event_watcher.DELIVERY_DB = self.dir / 'delivery.db'
        event_watcher.ORDERS_CSV = self.dir / 'orders.csv'
        event_watcher.RESOURCES_CSV = self.dir / 'resources.csv'
        task_engine.init()
        event_watcher.init()
        self._write_fixtures()

    def tearDown(self):
        (task_engine.DB, event_watcher.DB, event_watcher.DELIVERY_DB,
         event_watcher.ORDERS_CSV, event_watcher.RESOURCES_CSV) = self._saved
        self._tmp.cleanup()

    def _write_fixtures(self):
        c = sqlite3.connect(str(event_watcher.DELIVERY_DB))
        c.execute('CREATE TABLE orders(id TEXT PRIMARY KEY, customer TEXT, product TEXT, qty INTEGER, '
                  'requested_date TEXT, promised_date TEXT, status TEXT, risk TEXT, confidence REAL, '
                  'notes TEXT, created_at TEXT)')
        c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                  ('ORD-T1', '测试客户甲', '三层瓦楞外箱', 1000, '2027-01-10', '2027-01-09',
                   '待排产', '中', 0.8, '关键纸种库存不足，需采购确认', '2026-12-21 00:00:00'))
        c.commit()
        c.close()
        # 到料日期缺失 → 缺料规则命中
        event_watcher.ORDERS_CSV.write_text(
            'id,customer,product,due_date,material_eta\nORD-T2,测试客户乙,五层瓦楞外箱,2027-01-15,\n',
            encoding='utf-8')
        # 可用工时 120 < 阈值 400 → 设备停机规则命中
        event_watcher.RESOURCES_CSV.write_text(
            'code,name,daily_minutes,bottleneck\nW1,瓦线,120,1\n', encoding='utf-8')


class TestTaskCreation(TaskEngineTestBase):
    def test_create_persists_and_traces(self):
        tid = task_engine.create_task('测试交期变更', 'order_date_change',
                                      {'order_no': '400000227273', 'old_date': '2027-01-12',
                                       'new_date': '2027-01-09'}, source='test')
        self.assertTrue(tid.startswith('TASK-'))
        t = task_engine.get_task(tid)
        self.assertEqual(t['status'], 'pending')
        self.assertEqual(t['step_index'], 0)
        self.assertEqual(t['step_total'], len(task_engine.WORKFLOWS['order_date_change']['steps']))
        self.assertEqual(len(t['trace']), 1)          # 创建任务那一条
        self.assertEqual(t['trace'][0]['actor'], 'system')
        self.assertEqual(t['payload']['order_no'], '400000227273')
        # 落盘了：换一个新连接（模拟另一个进程）还能读到
        c = sqlite3.connect(str(task_engine.DB))
        n = c.execute('SELECT COUNT(*) FROM tasks').fetchone()[0]
        c.close()
        self.assertEqual(n, 1)


class TestStateMachine(TaskEngineTestBase):
    def test_pending_running_waiting_human_done(self):
        tid = task_engine.create_task('状态流转', 'order_date_change',
                                      {'order_no': '400000227273', 'old_date': '2027-01-12',
                                       'new_date': '2027-01-09'}, source='test')
        r1 = task_engine.resume(tid, approver='tester')
        self.assertTrue(r1['ok'])
        self.assertEqual(r1['task']['status'], 'waiting_human')   # 停在人工确认
        self.assertEqual(r1['task']['step_name'], '人工确认新交期')
        self.assertEqual(r1['task']['progress'], 50)

        r2 = task_engine.resume(tid, approver='tester')
        self.assertEqual(r2['task']['status'], 'done')
        self.assertEqual(r2['task']['progress'], 100)
        self.assertTrue(r2['task']['approved_by'])
        # 三档交期算出来了，并且标注是本地规则演示
        self.assertIn('tier_likely', r2['task']['result'])
        self.assertIn('演示', r2['task']['result']['algorithm'])
        actors = [x['actor'] for x in r2['task']['trace']]
        self.assertIn('planner', actors)
        self.assertIn('scheduler', actors)
        self.assertTrue(any('人工确认通过' in x['summary'] for x in r2['task']['trace']))

        # done 是终态：不能再恢复，也不能被非法迁移
        r3 = task_engine.resume(tid)
        self.assertFalse(r3['ok'])
        with self.assertRaises(task_engine.TransitionError):
            task_engine._set_status(tid, 'pending')

    def test_waiting_human_is_not_auto_approved(self):
        tid = task_engine.create_task('闸门校验', 'manual', {'note': 'x'}, source='test')
        task_engine.resume(tid)
        t = task_engine.get_task(tid)
        self.assertEqual(t['status'], 'waiting_human')
        self.assertEqual(t['step_index'], 1)          # 停在确认步骤，没有越过


class TestResumeAfterRestart(TaskEngineTestBase):
    def test_recover_running_task_and_continue_from_breakpoint(self):
        tid = task_engine.create_task('断点恢复', 'order_date_change',
                                      {'order_no': '400000227273', 'old_date': '2027-01-12',
                                       'new_date': '2027-01-09'}, source='test')
        # 模拟：进程跑到第 2 步后被杀（库里留下 running + step_index=2）
        task_engine._set_status(tid, 'running', 'test', '模拟进程中断')
        task_engine._update(tid, step_index=2,
                            result='{"order_no": "400000227273", "old_date": "2027-01-12", '
                                   '"new_date": "2027-01-09", "delta_days": -3}')

        rec = task_engine.recover()
        self.assertEqual(rec['recovered'], 1)
        t = task_engine.get_task(tid)
        self.assertEqual(t['status'], 'pending')      # 退回可恢复状态
        self.assertEqual(t['step_index'], 2)          # 断点没丢
        self.assertTrue(any('服务重启' in x['step'] for x in t['trace']))

        # 恢复：从第 3 步继续，不重跑前两步
        r = task_engine.resume(tid, approver='tester')
        self.assertEqual(r['task']['status'], 'waiting_human')
        self.assertEqual(r['task']['step_name'], '人工确认新交期')
        steps = [x['step'] for x in r['task']['trace']]
        self.assertNotIn('解析交期变更', steps)         # 前两步没有被重复执行
        self.assertIn('评估产能影响', steps)            # 从断点那一步接着跑

        r2 = task_engine.resume(tid, approver='tester')
        self.assertEqual(r2['task']['status'], 'done')
        self.assertEqual(r2['task']['attempt'], 1)

    def test_recover_ignores_finished_tasks(self):
        tid = task_engine.create_task('已完成任务', 'manual', {'note': 'x'}, source='test')
        task_engine.resume(tid)
        task_engine.resume(tid)
        self.assertEqual(task_engine.get_task(tid)['status'], 'done')
        self.assertEqual(task_engine.recover()['recovered'], 0)


class TestEventWatcher(TaskEngineTestBase):
    def test_scan_creates_events_and_tasks_then_dedups(self):
        r1 = event_watcher.scan('test')
        # 缺料 2 条（CSV 到料缺失 + 交付库备注库存不足）+ 停机 1 条；交期变更首轮只记基线
        self.assertEqual(r1['created'], 3)
        self.assertEqual(r1['tasks_created'], 3)
        types = sorted({e['type'] for e in r1['events']})
        self.assertEqual(types, ['machine_down', 'material_shortage'])

        r2 = event_watcher.scan('test')
        self.assertEqual(r2['created'], 0)
        self.assertEqual(r2['deduped'], 3)            # 同一事件不重复触发

        tasks = task_engine.list_tasks()['tasks']
        self.assertEqual(len(tasks), 3)
        for t in tasks:
            self.assertEqual(t['status'], 'waiting_human')   # 自动推进到人工确认就停

        events = event_watcher.list_events()['events']
        self.assertEqual(len(events), 3)
        self.assertTrue(all(e['task_id'] for e in events))
        self.assertTrue(all(e['task_status'] == 'waiting_human' for e in events))

    def test_order_date_change_detected_against_baseline(self):
        event_watcher.scan('test')                    # 首轮：记基线，不报交期变更
        c = sqlite3.connect(str(event_watcher.DELIVERY_DB))
        c.execute("UPDATE orders SET promised_date='2027-01-12' WHERE id='ORD-T1'")
        c.commit()
        c.close()
        r = event_watcher.scan('test')
        self.assertEqual(r['created'], 1)
        ev = r['events'][0]
        self.assertEqual(ev['type'], 'order_date_change')
        self.assertIn('延后', ev['title'])
        t = task_engine.get_task(ev['task_id'])
        self.assertEqual(t['kind'], 'order_date_change')
        self.assertEqual(t['status'], 'waiting_human')

    def test_demo_event_dedup_and_reset(self):
        d1 = event_watcher.trigger_demo_event()
        self.assertTrue(d1['created'])
        self.assertTrue(d1['task_id'])
        self.assertEqual(task_engine.get_task(d1['task_id'])['payload']['order_no'], '400000227273')

        d2 = event_watcher.trigger_demo_event()
        self.assertFalse(d2['created'])
        self.assertTrue(d2['deduped'])

        d3 = event_watcher.trigger_demo_event(reset=True)   # 显式重放
        self.assertTrue(d3['created'])
        self.assertEqual(len(event_watcher.list_events()['events']), 1)


if __name__ == '__main__':
    unittest.main()
