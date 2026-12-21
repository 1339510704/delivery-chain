# -*- coding: utf-8 -*-
"""长期任务引擎：任务持久化 + 状态机 + 断点恢复 + 逐步 trace。

为什么需要它
------------
交期承诺链路上的动作（重算交期、催料、改期、停机调整）不是一次 HTTP 请求能做完的：
要么要等人工确认，要么服务中途重启。所以任务必须落盘、可暂停、可从中断的那一步接着跑，
并且每一步都要留痕（谁做的、花了多久、结论是什么），否则事后无法追责。

存储
----
data/tasks.db（SQLite 单文件，只用标准库，不需要额外服务）

状态机
------
    pending → running → waiting_human → done / failed
    failed 允许重试回 running；running → pending 只用于进程中断后的断点回退（recover）
    done 是终态，不再迁移
非法迁移直接抛 TransitionError，不会"悄悄跳状态"。

断点恢复
--------
任务把"下一个要执行的步骤序号"（step_index）落盘。服务重启时 recover() 把上次进程
遗留的 running 任务退回 pending 并写一条 trace；resume() 从 step_index 继续，不从头重跑。

trace 字段：步骤名 / 执行者 / 耗时(ms) / 结果摘要 / 时间。
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'data' / 'tasks.db'

STATES = ('pending', 'running', 'waiting_human', 'done', 'failed')
STATE_LABELS = {
    'pending': '待执行',
    'running': '执行中',
    'waiting_human': '等待人工',
    'done': '已完成',
    'failed': '失败',
}
ALLOWED = {
    'pending': {'running'},
    # running → pending 只给"服务重启、进程中断"这一种情况用（见 recover）
    'running': {'waiting_human', 'done', 'failed', 'pending'},
    'waiting_human': {'running', 'failed'},
    'done': set(),
    'failed': {'running'},
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks(
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  kind TEXT NOT NULL,
  status TEXT NOT NULL,
  payload TEXT,
  result TEXT,
  step_index INTEGER DEFAULT 0,
  progress INTEGER DEFAULT 0,
  attempt INTEGER DEFAULT 1,
  source TEXT DEFAULT 'manual',
  ref TEXT DEFAULT '',
  approved_by TEXT DEFAULT '',
  error TEXT DEFAULT '',
  created_at REAL,
  updated_at REAL,
  started_at REAL,
  finished_at REAL
);
CREATE TABLE IF NOT EXISTS task_trace(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id TEXT NOT NULL,
  seq INTEGER NOT NULL,
  step TEXT,
  actor TEXT,
  status TEXT,
  summary TEXT,
  duration_ms INTEGER,
  created_at REAL
);
CREATE INDEX IF NOT EXISTS idx_trace_task ON task_trace(task_id, seq);
CREATE INDEX IF NOT EXISTS idx_task_status ON tasks(status);
"""

_LOCK = threading.RLock()
_DRIVING = set()


class TransitionError(Exception):
    """非法的状态迁移。"""


# ---------------------------------------------------------------- 基础工具
def init():
    """建表（幂等）。"""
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


def _json(text, default):
    try:
        return json.loads(text) if text else default
    except Exception:
        return default


def _dumps(obj):
    return json.dumps(obj, ensure_ascii=False, default=str)


def _to_date(text):
    """尽量把字符串解析成 date，解析不了返回 None。"""
    if not text:
        return None
    try:
        return date.fromisoformat(str(text)[:10])
    except Exception:
        return None


def _day_diff(old, new):
    """new - old 的天数差；解析不了返回 0。"""
    a, b = _to_date(old), _to_date(new)
    if not a or not b:
        return 0
    return (b - a).days


# ---------------------------------------------------------------- 步骤实现
# 每个步骤签名：fn(ctx) -> 摘要字符串；可在 ctx['result'] 里补充结构化结果。
# 计算口径全部是"本地规则演示"，摘要里如实标注，不冒充 APS 有限产能排程结果。

def _st_parse_change(ctx):
    p = ctx['payload']
    old = p.get('old_date') or p.get('promised_date') or ''
    new = p.get('new_date') or p.get('requested_date') or ''
    order = p.get('order_no') or p.get('order_id') or '未知订单'
    days = _day_diff(old, new)
    ctx['result'].update({'order_no': order, 'old_date': old, 'new_date': new, 'delta_days': days})
    if not (old and new):
        return f'生产订单 {order} 缺少可比交期，按当前承诺继续处理'
    word = '提前' if days < 0 else ('延后' if days > 0 else '不变')
    return f'生产订单 {order} 交期由 {old} {word} {abs(days)} 天至 {new}（来源：{p.get("source", "事件")}）'


def _st_replan(ctx):
    r = ctx['result']
    new = r.get('new_date') or date.today().isoformat()
    base = _to_date(new) or date.today()
    delta = abs(int(r.get('delta_days') or 0))
    earliest = base - timedelta(days=1)
    latest = base + timedelta(days=2)
    confidence = max(0.5, min(0.95, 0.82 - 0.03 * delta))
    r.update({
        'tier_earliest': earliest.isoformat(),
        'tier_likely': base.isoformat(),
        'tier_latest': latest.isoformat(),
        'confidence': round(confidence, 2),
        'algorithm': '本地规则三档交期（演示口径，不是 engine/optimizer.py 的工序级有限产能排程）',
    })
    return (f'三档交期：最早 {earliest.isoformat()} / 最可能 {base.isoformat()} / '
            f'最晚 {latest.isoformat()}，把握度 {confidence:.0%}（本地规则演示）')


def _st_impact(ctx):
    r = ctx['result']
    days = abs(int(r.get('delta_days') or 0))
    minutes = int(ctx['payload'].get('daily_minutes') or 480)
    needed = days * minutes
    ctx['result'].update({'capacity_minutes_needed': needed})
    if days == 0:
        return '交期未变化，不涉及产能重排'
    return f'提前 {days} 天需要在瓶颈资源上再挤 {needed} 分钟产能（按 {minutes} 分钟/天估算），可能挤掉已排订单'


def _st_notify(ctx):
    r = ctx['result']
    text = (f'【交期变更通知草稿】生产订单 {r.get("order_no")}：原交期 {r.get("old_date")}，'
            f'现交期 {r.get("tier_likely")}（最早 {r.get("tier_earliest")} / 最晚 {r.get("tier_latest")}），'
            f'把握度 {int(round(float(r.get("confidence") or 0) * 100))}%。请生产与客服确认后对外发布。')
    ctx['result']['notification'] = text
    return '已生成通知草稿（未发送；发送需要人工确认后走正式通道）'


def _st_archive(ctx):
    ctx['result']['archived_at'] = _fmt(_now())
    return '结论已归档到任务 trace，可供审计追溯'


def _st_check_shortage(ctx):
    p = ctx['payload']
    order = p.get('order_no') or p.get('order_id') or '未知订单'
    material = p.get('material') or p.get('product') or '未标注物料'
    eta = p.get('material_eta') or p.get('eta') or ''
    due = p.get('due_date') or p.get('requested_date') or ''
    gap = _day_diff(eta, due) if (eta and due) else 0
    ctx['result'].update({'order_no': order, 'material': material, 'material_eta': eta, 'due_date': due,
                          'eta_vs_due_days': gap})
    if not eta:
        return f'订单 {order}（{material}）到料日期未确认，按缺料风险处理'
    return f'订单 {order}（{material}）到料 {eta}，客户要求 {due}，到料比要求晚 {max(0, -gap)} 天'


def _st_shortage_impact(ctx):
    r = ctx['result']
    late = max(0, -int(r.get('eta_vs_due_days') or 0))
    delay = late if late else 1
    ctx['result'].update({'expected_delay_days': delay})
    return f'预计交期顺延 {delay} 天（本地规则估算）；可选项：催料 / 改期 / 替代料'


def _st_shortage_notify(ctx):
    r = ctx['result']
    ctx['result']['notification'] = (
        f'【催料单草稿】订单 {r.get("order_no")}：物料 {r.get("material")}，'
        f'到料 {r.get("material_eta") or "未确认"}，客户要求 {r.get("due_date")}，'
        f'预计顺延 {r.get("expected_delay_days")} 天。请采购确认供应商到料计划。')
    return '已生成催料单草稿（未发送）'


def _st_locate_resource(ctx):
    p = ctx['payload']
    res = p.get('resource') or p.get('resource_code') or '未指定资源'
    minutes = int(p.get('daily_minutes') or 480)
    observed = int(p.get('observed_minutes') or 0)
    lost = max(0, minutes - observed)
    ctx['result'].update({'resource': res, 'daily_minutes': minutes,
                          'observed_minutes': observed, 'lost_minutes': lost})
    return f'受影响资源 {res}：标准 {minutes} 分钟/天，实际可用 {observed} 分钟/天'


def _st_machine_impact(ctx):
    r = ctx['result']
    lost = int(r.get('lost_minutes') or 0)
    hours = round(lost / 60, 1)
    ctx['result'].update({'lost_hours': hours})
    return f'停机损失约 {hours} 小时产能（本地估算）；可选项：转序 / 加班 / 改期'


def _st_manual_note(ctx):
    p = ctx['payload']
    return f'已记录任务：{p.get("note") or ctx["task"]["title"]}'


# ---------------------------------------------------------------- 工作流定义
# gate=True 的步骤会停在 waiting_human，等人工确认后再 resume 继续。

WORKFLOWS = {
    'order_date_change': {
        'name': '订单交期变更处置',
        'steps': [
            {'key': 'parse', 'name': '解析交期变更', 'actor': 'planner', 'run': _st_parse_change},
            {'key': 'replan', 'name': '重算三档交期', 'actor': 'scheduler', 'run': _st_replan},
            {'key': 'impact', 'name': '评估产能影响', 'actor': 'risk', 'run': _st_impact},
            {'key': 'confirm', 'name': '人工确认新交期', 'actor': 'human', 'gate': True,
             'confirm': '请计划员确认是否接受变更后的交期，并同步生产与客户'},
            {'key': 'notify', 'name': '生成通知草稿', 'actor': 'notifier', 'run': _st_notify},
            {'key': 'archive', 'name': '归档结论', 'actor': 'auditor', 'run': _st_archive},
        ],
    },
    'material_shortage': {
        'name': '物料缺料处置',
        'steps': [
            {'key': 'check', 'name': '核对缺料情况', 'actor': 'material', 'run': _st_check_shortage},
            {'key': 'impact', 'name': '估算交期影响', 'actor': 'planner', 'run': _st_shortage_impact},
            {'key': 'confirm', 'name': '人工确认处置方式', 'actor': 'human', 'gate': True,
             'confirm': '请确认处置方式：催料 / 改期 / 替代料'},
            {'key': 'notify', 'name': '生成催料单草稿', 'actor': 'notifier', 'run': _st_shortage_notify},
            {'key': 'archive', 'name': '归档结论', 'actor': 'auditor', 'run': _st_archive},
        ],
    },
    'machine_down': {
        'name': '设备停机处置',
        'steps': [
            {'key': 'locate', 'name': '定位受影响资源', 'actor': 'equipment', 'run': _st_locate_resource},
            {'key': 'impact', 'name': '估算停机损失', 'actor': 'planner', 'run': _st_machine_impact},
            {'key': 'confirm', 'name': '人工确认调整方案', 'actor': 'human', 'gate': True,
             'confirm': '请确认调整方案：转序 / 加班 / 改期'},
            {'key': 'archive', 'name': '归档结论', 'actor': 'auditor', 'run': _st_archive},
        ],
    },
    'manual': {
        'name': '通用人工任务',
        'steps': [
            {'key': 'note', 'name': '记录任务内容', 'actor': 'system', 'run': _st_manual_note},
            {'key': 'confirm', 'name': '人工确认', 'actor': 'human', 'gate': True,
             'confirm': '请确认该任务的处理结论'},
            {'key': 'archive', 'name': '归档结论', 'actor': 'auditor', 'run': _st_archive},
        ],
    },
}


def _steps(kind):
    return WORKFLOWS.get(kind, WORKFLOWS['manual'])['steps']


def _kind_name(kind):
    return WORKFLOWS.get(kind, WORKFLOWS['manual'])['name']


# ---------------------------------------------------------------- trace
def _next_seq(c, task_id):
    row = c.execute('SELECT COALESCE(MAX(seq), 0) AS m FROM task_trace WHERE task_id=?',
                    (task_id,)).fetchone()
    return int(row['m']) + 1


def _trace(task_id, step, actor, status, summary, duration_ms=0):
    with _LOCK:
        c = _connect()
        c.execute('INSERT INTO task_trace(task_id,seq,step,actor,status,summary,duration_ms,created_at) '
                  'VALUES(?,?,?,?,?,?,?,?)',
                  (task_id, _next_seq(c, task_id), step, actor, status,
                   str(summary)[:400], int(duration_ms or 0), _now()))
        c.commit()
        c.close()


def _trace_rows(c, task_id):
    return [dict(r) for r in c.execute(
        'SELECT * FROM task_trace WHERE task_id=? ORDER BY seq', (task_id,)).fetchall()]


# ---------------------------------------------------------------- 任务读写
def create_task(title, kind='manual', payload=None, source='manual', ref='', actor='system'):
    """建任务（pending）。payload 原样落盘，供步骤读取。"""
    tid = 'TASK-%s-%s' % (time.strftime('%Y%m%d%H%M%S'), uuid.uuid4().hex[:4].upper())
    ts = _now()
    with _LOCK:
        c = _connect()
        c.execute('INSERT INTO tasks(id,title,kind,status,payload,result,step_index,progress,attempt,'
                  'source,ref,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                  (tid, title, kind, 'pending', _dumps(payload or {}), _dumps({}), 0, 0, 1,
                   source, ref, ts, ts))
        c.commit()
        c.close()
    _trace(tid, '创建任务', actor, 'ok', f'{_kind_name(kind)}，来源 {source}{("，关联 " + ref) if ref else ""}')
    return tid


def _row_task(c, tid):
    row = c.execute('SELECT * FROM tasks WHERE id=?', (tid,)).fetchone()
    return dict(row) if row else None


def _shape(task, trace=None):
    """把库里的行整理成接口返回结构。"""
    steps = _steps(task['kind'])
    idx = int(task.get('step_index') or 0)
    done = task['status'] == 'done'
    step_view = []
    for i, s in enumerate(steps):
        if done or i < idx:
            st = 'done'
        elif i == idx and task['status'] in ('running', 'waiting_human', 'failed'):
            st = 'current'
        else:
            st = 'todo'
        step_view.append({'key': s['key'], 'name': s['name'], 'actor': s['actor'],
                          'gate': bool(s.get('gate')), 'state': st})
    current = steps[idx]['name'] if idx < len(steps) else '全部步骤完成'
    out = {
        'id': task['id'],
        'title': task['title'],
        'kind': task['kind'],
        'kind_name': _kind_name(task['kind']),
        'status': task['status'],
        'status_label': STATE_LABELS.get(task['status'], task['status']),
        'payload': _json(task.get('payload'), {}),
        'result': _json(task.get('result'), {}),
        'step_index': idx,
        'step_total': len(steps),
        'step_name': current,
        'progress': int(task.get('progress') or 0),
        'attempt': int(task.get('attempt') or 1),
        'source': task.get('source') or '',
        'ref': task.get('ref') or '',
        'approved_by': task.get('approved_by') or '',
        'error': task.get('error') or '',
        'created_at': task.get('created_at'),
        'updated_at': task.get('updated_at'),
        'created_text': _fmt(task.get('created_at')),
        'updated_text': _fmt(task.get('updated_at')),
        'steps': step_view,
    }
    if trace is not None:
        out['trace'] = [{
            'seq': t['seq'], 'step': t['step'], 'actor': t['actor'], 'status': t['status'],
            'summary': t['summary'], 'duration_ms': t['duration_ms'],
            'time': _fmt(t['created_at']),
        } for t in trace]
    return out


def get_task(task_id, with_trace=True):
    c = _connect()
    task = _row_task(c, task_id)
    if not task:
        c.close()
        return None
    trace = _trace_rows(c, task_id) if with_trace else None
    c.close()
    return _shape(task, trace)


def list_tasks(status=None, limit=50, kind=None):
    c = _connect()
    sql = 'SELECT * FROM tasks'
    where, args = [], []
    if status:
        where.append('status=?')
        args.append(status)
    if kind:
        where.append('kind=?')
        args.append(kind)
    if where:
        sql += ' WHERE ' + ' AND '.join(where)
    sql += ' ORDER BY created_at DESC LIMIT ?'
    args.append(int(limit))
    rows = [dict(r) for r in c.execute(sql, tuple(args)).fetchall()]
    counts = {r['status']: r['n'] for r in c.execute(
        'SELECT status, COUNT(*) n FROM tasks GROUP BY status').fetchall()}
    c.close()
    stats = {'total': sum(counts.values())}
    for s in STATES:
        stats[s] = counts.get(s, 0)
    return {'tasks': [_shape(r) for r in rows], 'stats': stats,
            'states': [{'key': s, 'label': STATE_LABELS[s]} for s in STATES],
            'db': str(DB)}


# ---------------------------------------------------------------- 状态机
def _set_status(tid, new, actor='system', note=''):
    if new not in STATES:
        raise TransitionError('未知状态：%s' % new)
    with _LOCK:
        c = _connect()
        task = _row_task(c, tid)
        if not task:
            c.close()
            return None
        cur = task['status']
        if cur == new:
            c.close()
            return task
        if new not in ALLOWED.get(cur, set()):
            c.close()
            raise TransitionError('非法状态迁移：%s → %s' % (cur, new))
        ts = _now()
        sets = ['status=?', 'updated_at=?']
        args = [new, ts]
        if new == 'running':
            if not task.get('started_at'):
                sets.append('started_at=?')
                args.append(ts)
        if new in ('done', 'failed'):
            sets.append('finished_at=?')
            args.append(ts)
        if new == 'done':
            sets.append('progress=?')
            args.append(100)
        args.append(tid)
        c.execute('UPDATE tasks SET %s WHERE id=?' % ', '.join(sets), tuple(args))
        c.commit()
        c.close()
    _trace(tid, '状态变更', actor, 'info',
           '状态 %s（%s）→ %s（%s）%s' % (cur, STATE_LABELS.get(cur, cur), new,
                                         STATE_LABELS.get(new, new), note))
    return {'from': cur, 'to': new}


def _update(tid, **fields):
    if not fields:
        return
    fields['updated_at'] = _now()
    cols = ', '.join('%s=?' % k for k in fields)
    with _LOCK:
        c = _connect()
        c.execute('UPDATE tasks SET %s WHERE id=?' % cols, tuple(fields.values()) + (tid,))
        c.commit()
        c.close()


# ---------------------------------------------------------------- 执行
def _drive(task_id):
    """从 step_index 开始推进，直到需要人工确认 / 完成 / 失败。"""
    while True:
        c = _connect()
        task = _row_task(c, task_id)
        c.close()
        if not task:
            raise KeyError(task_id)
        steps = _steps(task['kind'])
        idx = int(task.get('step_index') or 0)
        if idx >= len(steps):
            _update(task_id, progress=100)
            _set_status(task_id, 'done', 'task-engine', '全部步骤执行完毕')
            return get_task(task_id)
        step = steps[idx]
        total = len(steps)

        # 人工确认闸门：停在 waiting_human，不推进 step_index
        if step.get('gate'):
            _update(task_id, progress=int(round(100.0 * idx / total)))
            _set_status(task_id, 'waiting_human', 'task-engine', '等待人工确认')
            _trace(task_id, step['name'], 'human', 'waiting',
                   step.get('confirm') or '需要人工确认后继续')
            return get_task(task_id)

        ctx = {'task': task, 'payload': _json(task.get('payload'), {}),
               'result': _json(task.get('result'), {})}
        t0 = time.perf_counter()
        try:
            summary = step['run'](ctx)
        except Exception as e:  # 步骤异常 → 任务失败，错误落盘
            dur = int((time.perf_counter() - t0) * 1000)
            msg = '%s: %s' % (type(e).__name__, e)
            _trace(task_id, step['name'], step['actor'], 'failed', msg, dur)
            _update(task_id, error=msg)
            _set_status(task_id, 'failed', 'task-engine', msg)
            return get_task(task_id)
        dur = int((time.perf_counter() - t0) * 1000)
        _trace(task_id, step['name'], step['actor'], 'ok', summary, dur)
        _update(task_id, step_index=idx + 1, result=_dumps(ctx['result']),
                progress=int(round(100.0 * (idx + 1) / total)))
        if idx + 1 >= total:
            _set_status(task_id, 'done', 'task-engine', '全部步骤执行完毕')
            return get_task(task_id)


def resume(task_id, approver='human'):
    """恢复任务：pending/failed 直接跑；waiting_human 视为人工确认通过后继续。"""
    task = get_task(task_id, with_trace=False)
    if not task:
        return None
    status = task['status']
    if status == 'done':
        return {'ok': False, 'message': '任务已完成，无需恢复', 'task': task}
    with _LOCK:
        if task_id in _DRIVING:
            return {'ok': False, 'message': '任务正在执行中，请稍后再试', 'task': task}
        _DRIVING.add(task_id)
    try:
        if status == 'waiting_human':
            idx = task['step_index']
            steps = _steps(task['kind'])
            name = steps[idx]['name'] if idx < len(steps) else '人工确认'
            _trace(task_id, name, approver, 'ok', '人工确认通过，继续执行')
            _update(task_id, step_index=idx + 1, approved_by=approver)
            _set_status(task_id, 'running', approver, '人工确认后恢复')
        elif status == 'failed':
            _update(task_id, attempt=int(task['attempt']) + 1, error='')
            _trace(task_id, '重试', approver, 'info', '失败后第 %d 次重试' % (int(task['attempt']) + 1))
            _set_status(task_id, 'running', approver, '失败重试')
        elif status == 'pending':
            _set_status(task_id, 'running', approver, '开始执行')
        elif status == 'running':
            _trace(task_id, '恢复执行', approver, 'info', '检测到执行中状态，从当前步骤继续')
        out = _drive(task_id)
        return {'ok': True, 'message': '已推进到：%s（%s）' % (out['status_label'], out['step_name']),
                'task': out}
    finally:
        with _LOCK:
            _DRIVING.discard(task_id)


def recover(actor='task-engine'):
    """服务重启调用：把上次进程遗留的 running 任务退回 pending，等人工/接口恢复。"""
    c = _connect()
    rows = [dict(r) for r in c.execute(
        "SELECT id, step_index, title FROM tasks WHERE status='running'").fetchall()]
    c.close()
    for r in rows:
        _set_status(r['id'], 'pending', actor, '服务重启，进程中断')
        _trace(r['id'], '服务重启', actor, 'info',
               '进程中断，任务停在「第 %d 步」之后，可调用 resume 从断点继续' % (int(r['step_index']) + 1))
    return {'recovered': len(rows), 'ids': [r['id'] for r in rows]}


def seed_demo():
    """首次启动塞一个演示任务，让任务中心有内容可看（幂等）。"""
    existing = list_tasks(limit=1)['tasks']
    if existing:
        return None
    tid = create_task('生产订单 400000227273 交期提前 3 天', 'order_date_change',
                      {'order_no': '400000227273', 'old_date': '2027-01-12', 'new_date': '2027-01-09',
                       'source': '启动演示数据'}, source='seed', ref='DEMO-SEED')
    resume(tid, approver='seed')
    return tid


if __name__ == '__main__':
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'list'
    init()
    if cmd == 'demo':
        tid = seed_demo()
        print(json.dumps(get_task(tid) if tid else list_tasks(), ensure_ascii=False, indent=2))
    elif cmd == 'recover':
        print(json.dumps(recover(), ensure_ascii=False))
    else:
        print(json.dumps(list_tasks(), ensure_ascii=False, indent=2))
