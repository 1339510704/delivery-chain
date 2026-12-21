# -*- coding: utf-8 -*-
"""主动事件机制：定时扫描业务变化 → 命中规则 → 建任务（复用 task_engine）。

和"人点按钮"的区别
------------------
交期承诺不是等人来问才处理的：订单交期被改、物料到不了、设备停了，这些变化本身就该
主动触发一次处置。所以这里定时扫（默认 60 秒，环境变量 DELIVERY_SCAN_INTERVAL 可改），
命中规则就建一条任务推进到"人工确认"，人确认后任务才继续。

三类规则（全部读本机已有数据，不联网、不碰 SAP 写接口）
------------------------------------------------------
1. order_date_change  订单交期变更：data/delivery.db 里 orders.promised_date 与上次扫描的基线不同
2. material_shortage  物料缺料：data/orders.csv 到料晚于要求 / data/delivery.db 备注里有缺料、库存不足
3. machine_down       设备停机：data/resources.csv 可用工时低于阈值（默认 400 分钟/天）

去重
----
每条事件有指纹（fingerprint，唯一索引），同一指纹只落一条、只建一个任务；
重复扫描返回 deduped 计数，不会重复触发。

演示事件
--------
trigger_demo_event() 手动造一条"生产订单 400000227273 交期提前 3 天"，用来现场演示
事件 → 任务 → 人工确认 → 完成的整条链路。它同样是去重的：第二次触发会被拦住，
需要重放时传 reset=True（删掉这条演示事件再触发）。
"""
from __future__ import annotations

import csv
import json
import os
import sqlite3
import threading
import time
from datetime import date
from pathlib import Path

import task_engine

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
DB = DATA / 'events.db'
DELIVERY_DB = DATA / 'delivery.db'
ORDERS_CSV = DATA / 'orders.csv'
RESOURCES_CSV = DATA / 'resources.csv'

SCAN_INTERVAL = int(os.environ.get('DELIVERY_SCAN_INTERVAL', '60'))
MIN_DAILY_MINUTES = int(os.environ.get('DELIVERY_MIN_DAILY_MINUTES', '400'))

TYPE_LABELS = {
    'order_date_change': '订单交期变更',
    'material_shortage': '物料缺料',
    'machine_down': '设备停机',
}
SEVERITY_LABELS = {'high': '高', 'mid': '中', 'low': '低'}

SCHEMA = """
CREATE TABLE IF NOT EXISTS watch_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  fingerprint TEXT UNIQUE,
  type TEXT NOT NULL,
  order_no TEXT DEFAULT '',
  severity TEXT DEFAULT 'mid',
  title TEXT NOT NULL,
  detail TEXT DEFAULT '',
  source TEXT DEFAULT '',
  payload TEXT DEFAULT '{}',
  status TEXT DEFAULT 'new',
  task_id TEXT DEFAULT '',
  created_at REAL,
  handled_at REAL
);
CREATE TABLE IF NOT EXISTS watch_baseline(
  key TEXT PRIMARY KEY,
  value TEXT,
  updated_at REAL
);
CREATE TABLE IF NOT EXISTS scan_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  trigger TEXT,
  started_at REAL,
  duration_ms INTEGER,
  found INTEGER,
  created INTEGER,
  deduped INTEGER,
  tasks_created INTEGER,
  note TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_event_type ON watch_events(type, created_at);
"""

_LOCK = threading.RLock()
_THREAD = None
_STOP = threading.Event()
_LAST = {'at': None, 'found': 0, 'created': 0, 'deduped': 0, 'tasks_created': 0, 'trigger': ''}


# ---------------------------------------------------------------- 基础
def init():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = _connect()
    c.commit()
    c.close()
    return {'ok': True, 'db': str(DB)}


def _connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB), timeout=15)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def _now():
    return time.time()


def _fmt(ts):
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts)) if ts else ''


def _read_csv(path):
    if not path.exists():
        return []
    try:
        with open(path, 'r', encoding='utf-8-sig', newline='') as f:
            return list(csv.DictReader(f))
    except Exception:
        return []


def _read_orders_db():
    """读本机交付库里的订单快照（只读，连不上就返回空，不影响扫描）。"""
    if not DELIVERY_DB.exists():
        return []
    try:
        c = sqlite3.connect(str(DELIVERY_DB), timeout=5)
        c.row_factory = sqlite3.Row
        rows = [dict(r) for r in c.execute(
            'SELECT id, customer, product, status, requested_date, promised_date, notes FROM orders'
        ).fetchall()]
        c.close()
        return rows
    except Exception:
        return []


def _baseline_get(key):
    c = _connect()
    row = c.execute('SELECT value FROM watch_baseline WHERE key=?', (key,)).fetchone()
    c.close()
    return row['value'] if row else None


def _baseline_set(key, value):
    with _LOCK:
        c = _connect()
        c.execute('INSERT INTO watch_baseline(key,value,updated_at) VALUES(?,?,?) '
                  'ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at',
                  (key, str(value), _now()))
        c.commit()
        c.close()


# ---------------------------------------------------------------- 规则
def _rule_order_date_change():
    """订单承诺交期与上次扫描基线不同 → 交期变更事件。"""
    out = []
    for o in _read_orders_db():
        oid = o.get('id')
        promised = (o.get('promised_date') or '').strip()
        if not oid or not promised:
            continue
        key = 'order:%s:promised' % oid
        old = _baseline_get(key)
        if old is None:  # 第一次扫描只记基线，不报事件
            _baseline_set(key, promised)
            continue
        if old == promised:
            continue
        try:
            delta = (date.fromisoformat(promised[:10]) - date.fromisoformat(old[:10])).days
        except Exception:
            delta = 0
        word = '提前' if delta < 0 else ('延后' if delta > 0 else '调整')
        out.append({
            'fingerprint': 'order_change:%s:%s->%s' % (oid, old, promised),
            'type': 'order_date_change',
            'order_no': oid,
            'severity': 'high' if delta > 0 else 'mid',
            'title': '订单 %s 承诺交期由 %s %s至 %s' % (oid, old, word, promised),
            'detail': '客户要求 %s，原承诺 %s，现承诺 %s（%s %d 天）' % (
                o.get('requested_date') or '—', old, promised, word, abs(delta)),
            'source': 'data/delivery.db orders',
            'payload': {'order_no': oid, 'old_date': old, 'new_date': promised,
                        'delta_days': delta, 'requested_date': o.get('requested_date') or '',
                        'product': o.get('product') or '', 'source': '订单交期变更扫描'},
        })
        _baseline_set(key, promised)
    return out


def _rule_material_shortage():
    """到料晚于要求日期，或备注/状态明确写了缺料。"""
    out = []
    for r in _read_csv(ORDERS_CSV):
        oid = (r.get('id') or '').strip()
        due = (r.get('due_date') or '').strip()
        eta = (r.get('material_eta') or '').strip()
        if not oid:
            continue
        bad = False
        if not eta:
            bad = True
        elif due and eta >= due:
            bad = True
        if not bad:
            continue
        out.append({
            'fingerprint': 'shortage:csv:%s:%s' % (oid, eta or 'none'),
            'type': 'material_shortage',
            'order_no': oid,
            'severity': 'high',
            'title': '订单 %s 物料到料晚于要求交期' % oid,
            'detail': '客户 %s · %s · 到料 %s / 要求 %s' % (
                r.get('customer') or '—', r.get('product') or '—', eta or '未确认', due or '未确认'),
            'source': 'data/orders.csv',
            'payload': {'order_no': oid, 'material': r.get('product') or r.get('material') or '',
                        'material_eta': eta, 'due_date': due, 'source': '物料缺料扫描'},
        })
    keywords = ('缺料', '库存不足', '未到料', '待采购')
    for o in _read_orders_db():
        notes = o.get('notes') or ''
        status = o.get('status') or ''
        if not any(k in notes for k in keywords):
            continue
        oid = o.get('id')
        out.append({
            'fingerprint': 'shortage:db:%s:%s' % (oid, status),
            'type': 'material_shortage',
            'order_no': oid,
            'severity': 'high',
            'title': '订单 %s 存在缺料风险（%s）' % (oid, status or '状态未标注'),
            'detail': notes or '状态标注为 %s' % status,
            'source': 'data/delivery.db orders.notes',
            'payload': {'order_no': oid, 'material': o.get('product') or '',
                        'material_eta': '', 'due_date': o.get('requested_date') or '',
                        'source': '订单备注缺料扫描'},
        })
    return out


def _rule_machine_down():
    """可用工时明显低于标准 → 设备停机/降速事件。"""
    out = []
    for r in _read_csv(RESOURCES_CSV):
        code = (r.get('code') or '').strip()
        try:
            minutes = int(float(r.get('daily_minutes') or 0))
        except Exception:
            continue
        if not code or minutes <= 0:
            continue
        if minutes >= MIN_DAILY_MINUTES:
            continue
        out.append({
            'fingerprint': 'machine:%s:%d' % (code, minutes),
            'type': 'machine_down',
            'order_no': '',
            'severity': 'high' if minutes < MIN_DAILY_MINUTES / 2 else 'mid',
            'title': '设备 %s（%s）可用工时异常：%d 分钟/天' % (code, r.get('name') or '', minutes),
            'detail': '标准阈值 %d 分钟/天，当前 %d 分钟/天，缺口 %d 分钟' % (
                MIN_DAILY_MINUTES, minutes, MIN_DAILY_MINUTES - minutes),
            'source': 'data/resources.csv',
            'payload': {'resource': code, 'resource_name': r.get('name') or '',
                        'daily_minutes': 480, 'observed_minutes': minutes,
                        'source': '设备可用工时扫描'},
        })
    return out


RULES = (_rule_order_date_change, _rule_material_shortage, _rule_machine_down)


# ---------------------------------------------------------------- 落库与建任务
def _insert_event(ev):
    """按指纹插入；已存在返回 (id, False)。"""
    with _LOCK:
        c = _connect()
        row = c.execute('SELECT id FROM watch_events WHERE fingerprint=?', (ev['fingerprint'],)).fetchone()
        if row:
            c.close()
            return row['id'], False
        cur = c.execute(
            'INSERT INTO watch_events(fingerprint,type,order_no,severity,title,detail,source,payload,'
            'status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',
            (ev['fingerprint'], ev['type'], ev.get('order_no') or '', ev.get('severity') or 'mid',
             ev['title'], ev.get('detail') or '', ev.get('source') or '',
             json.dumps(ev.get('payload') or {}, ensure_ascii=False), 'new', _now()))
        eid = cur.lastrowid
        c.commit()
        c.close()
    return eid, True


def _spawn_task(eid, ev):
    """事件 → 任务：建任务并推进到人工确认。"""
    kind = ev['type'] if ev['type'] in task_engine.WORKFLOWS else 'manual'
    payload = dict(ev.get('payload') or {})
    payload['event_id'] = eid
    tid = task_engine.create_task(ev['title'], kind, payload,
                                  source='event_watcher', ref='EVENT-%d' % eid,
                                  actor='event_watcher')
    try:
        task_engine.resume(tid, approver='event_watcher')
    except Exception as e:  # 任务推进失败不影响事件落库
        with _LOCK:
            c = _connect()
            c.execute("UPDATE watch_events SET status='task_error', task_id=? WHERE id=?", (tid, eid))
            c.commit()
            c.close()
        return tid, str(e)
    with _LOCK:
        c = _connect()
        c.execute("UPDATE watch_events SET status='tasked', task_id=?, handled_at=? WHERE id=?",
                  (tid, _now(), eid))
        c.commit()
        c.close()
    return tid, ''


def scan(trigger='auto'):
    """跑一轮扫描。返回本轮命中/新建/去重/建任务数量。"""
    t0 = time.perf_counter()
    started = _now()
    found = []
    for rule in RULES:
        try:
            found.extend(rule())
        except Exception as e:  # 单条规则出错不影响其他规则
            found.append({'fingerprint': 'rule_error:%s:%d' % (rule.__name__, int(_now())),
                          'type': 'rule_error', 'title': '规则 %s 执行失败' % rule.__name__,
                          'detail': str(e), 'severity': 'low', 'source': 'event_watcher',
                          'order_no': '', 'payload': {}})
    created = deduped = tasks_created = 0
    new_events = []
    for ev in found:
        eid, is_new = _insert_event(ev)
        if not is_new:
            deduped += 1
            continue
        created += 1
        tid, err = _spawn_task(eid, ev)
        if tid:
            tasks_created += 1
        new_events.append({'id': eid, 'type': ev['type'], 'title': ev['title'],
                           'task_id': tid, 'error': err})
    dur = int((time.perf_counter() - t0) * 1000)
    with _LOCK:
        c = _connect()
        c.execute('INSERT INTO scan_log(trigger,started_at,duration_ms,found,created,deduped,tasks_created) '
                  'VALUES(?,?,?,?,?,?,?)', (trigger, started, dur, len(found), created, deduped, tasks_created))
        c.commit()
        c.close()
    _LAST.update({'at': _fmt(_now()), 'found': len(found), 'created': created,
                  'deduped': deduped, 'tasks_created': tasks_created, 'trigger': trigger})
    return {'ok': True, 'trigger': trigger, 'found': len(found), 'created': created,
            'deduped': deduped, 'tasks_created': tasks_created, 'duration_ms': dur,
            'events': new_events, 'at': _LAST['at']}


def trigger_demo_event(reset=False):
    """演示事件：生产订单 400000227273 交期提前 3 天。同一事件不会重复触发。"""
    fp = 'demo:400000227273:advance3'
    if reset:
        with _LOCK:
            c = _connect()
            c.execute('DELETE FROM watch_events WHERE fingerprint=?', (fp,))
            c.commit()
            c.close()
    ev = {
        'fingerprint': fp,
        'type': 'order_date_change',
        'order_no': '400000227273',
        'severity': 'high',
        'title': '生产订单 400000227273 交期提前 3 天（演示事件）',
        'detail': '模拟 SAP 生产订单交期变更：原交期 2027-01-12 → 新交期 2027-01-09，提前 3 天。'
                  '这是手动触发的演示事件，不是 SAP 实时数据。',
        'source': 'DEMO_MANUAL',
        'payload': {'order_no': '400000227273', 'old_date': '2027-01-12', 'new_date': '2027-01-09',
                    'delta_days': -3, 'source': '手动演示事件'},
    }
    eid, is_new = _insert_event(ev)
    if not is_new:
        c = _connect()
        row = c.execute('SELECT task_id FROM watch_events WHERE id=?', (eid,)).fetchone()
        c.close()
        return {'ok': True, 'created': False, 'deduped': True, 'event_id': eid,
                'task_id': row['task_id'] if row else '',
                'message': '该演示事件已触发过（同一事件不重复触发）；需要重放请传 demo_reset=true'}
    tid, err = _spawn_task(eid, ev)
    return {'ok': True, 'created': True, 'deduped': False, 'event_id': eid, 'task_id': tid,
            'message': '已生成演示事件并创建任务：%s' % (tid or '（任务创建失败）'),
            'error': err}


# ---------------------------------------------------------------- 查询
def list_events(limit=50, etype=None):
    c = _connect()
    sql = 'SELECT * FROM watch_events'
    args = []
    if etype:
        sql += ' WHERE type=?'
        args.append(etype)
    sql += ' ORDER BY created_at DESC LIMIT ?'
    args.append(int(limit))
    rows = [dict(r) for r in c.execute(sql, tuple(args)).fetchall()]
    counts = {r['type']: r['n'] for r in c.execute(
        'SELECT type, COUNT(*) n FROM watch_events GROUP BY type').fetchall()}
    last = c.execute('SELECT * FROM scan_log ORDER BY id DESC LIMIT 1').fetchone()
    c.close()

    task_status = {}
    try:
        for t in task_engine.list_tasks(limit=300)['tasks']:
            task_status[t['id']] = (t['status'], t['status_label'])
    except Exception:
        pass

    events = []
    for r in rows:
        st = task_status.get(r['task_id'])
        events.append({
            'id': r['id'], 'type': r['type'], 'type_label': TYPE_LABELS.get(r['type'], r['type']),
            'order_no': r['order_no'], 'severity': r['severity'],
            'severity_label': SEVERITY_LABELS.get(r['severity'], r['severity']),
            'title': r['title'], 'detail': r['detail'], 'source': r['source'],
            'status': r['status'], 'task_id': r['task_id'],
            'task_status': st[0] if st else '', 'task_status_label': st[1] if st else '',
            'created_at': r['created_at'], 'created_text': _fmt(r['created_at']),
        })
    return {
        'events': events,
        'stats': {'total': sum(counts.values()),
                  **{TYPE_LABELS.get(k, k): v for k, v in counts.items()}},
        'scan_interval': SCAN_INTERVAL,
        'watcher': status(),
        'last_scan': dict(last) if last else None,
        'last_scan_text': _fmt(last['started_at']) if last else '',
    }


def status():
    return {'running': bool(_THREAD and _THREAD.is_alive()),
            'interval': SCAN_INTERVAL,
            'last': dict(_LAST)}


# ---------------------------------------------------------------- 定时器
def _loop(interval, immediate=True):
    if immediate and not _STOP.is_set():
        try:
            scan('startup')
        except Exception:
            pass
    while not _STOP.wait(interval):
        try:
            scan('auto')
        except Exception:
            pass


def start(interval=None, immediate=True):
    """启动后台扫描线程（daemon，不阻塞主进程退出）。"""
    global _THREAD
    interval = int(interval or SCAN_INTERVAL)
    if _THREAD and _THREAD.is_alive():
        return {'started': False, 'interval': interval, 'message': '扫描线程已在运行'}
    _STOP.clear()
    _THREAD = threading.Thread(target=_loop, args=(interval, immediate),
                               name='event-watcher', daemon=True)
    _THREAD.start()
    return {'started': True, 'interval': interval}


def stop():
    _STOP.set()
    return {'stopped': True}


if __name__ == '__main__':
    import sys
    init()
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'scan'
    if cmd == 'demo':
        print(json.dumps(trigger_demo_event(), ensure_ascii=False, indent=2))
    elif cmd == 'list':
        print(json.dumps(list_events(), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(scan('cli'), ensure_ascii=False, indent=2))
