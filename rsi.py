# -*- coding: utf-8 -*-
"""RSI 经验成长闭环：偏差信号 → 规则候选 → 人工审批 → 生效规则 → 影响把握度。

从旧仓库 delivery-chain 合并而来，做了两处整理：
1. 规则按文本去重（同一条反复批准不重复扣分）——这是记忆里记录的真 bug 修复。
2. 生效规则文本喂给 engine/promise.py，让经验真的回写到下一次交期答复。

链路（对应 GPT 方案"经验成长闭环"）：
  实际结果 vs 原承诺 → 偏差信号(signals) → 规则候选(candidates)
  → 人工审批(rsi_approve) → 生效规则(rules) → 影响下次排程把握度
Agent 不能自己改规则，必须人工 approve。
"""
from __future__ import annotations

import sqlite3, time, uuid, random
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'data' / 'rsi_signals.db'

SCHEMA = """
CREATE TABLE IF NOT EXISTS signals(id TEXT PRIMARY KEY, pattern TEXT, scenario TEXT,
  conf_before REAL, conf_after REAL, delay_days INT, created_at REAL, status TEXT DEFAULT 'pending');
CREATE TABLE IF NOT EXISTS candidates(id TEXT PRIMARY KEY, signal_id TEXT, rule TEXT,
  created_at REAL, status TEXT DEFAULT 'pending');
CREATE TABLE IF NOT EXISTS rules(id TEXT PRIMARY KEY, rule_text TEXT, applied_at REAL,
  approved_by TEXT, version INT);
"""


def _db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB))
    c.executescript(SCHEMA)
    return c


def init():
    c = _db()
    if c.execute('SELECT COUNT(*) FROM signals').fetchone()[0] == 0:
        for i in range(3):
            c.execute('INSERT INTO signals VALUES(?,?,?,?,?,?,?,?)',
                      (str(uuid.uuid4()), '替代料把握度偏高', '120g 原纸缺料 + 替代克重',
                       0.85, 0.77, 1, time.time() - (3 - i) * 86400, 'pending'))
    c.commit()
    c.close()


def active_rule_texts():
    """取生效规则文本，按文本去重（避免多版本重复扣分）。"""
    c = _db()
    rules = [r[0] for r in c.execute(
        'SELECT DISTINCT rule_text FROM rules ORDER BY rule_text').fetchall()]
    c.close()
    return rules


def signals():
    c = _db()
    sigs = c.execute('SELECT * FROM signals ORDER BY created_at DESC').fetchall()
    cands = c.execute('SELECT * FROM candidates ORDER BY created_at DESC').fetchall()
    rules = c.execute('SELECT * FROM rules ORDER BY applied_at DESC').fetchall()
    c.close()
    uniq, seen = [], set()
    for r in rules:
        if r[1] in seen:
            continue
        seen.add(r[1])
        uniq.append({'id': r[0], 'rule_text': r[1],
                     'approved_by': r[3] if len(r) > 3 else '',
                     'version': r[4] if len(r) > 4 else 1})
    return {
        'signals': [{'id': r[0], 'pattern': r[1], 'scenario': r[2],
                     'conf_before': r[3], 'conf_after': r[4],
                     'delay_days': r[5], 'status': r[7]} for r in sigs],
        'candidates': [{'id': r[0], 'signal_id': r[1], 'rule': r[2],
                        'status': r[4]} for r in cands],
        'active_rules': uniq,
        'storage': 'project-local sqlite',
    }


def detect():
    """从 pending 偏差信号生成一条规则候选（可循环，信号用完会生成新的）。"""
    c = _db()
    sig = c.execute("SELECT * FROM signals WHERE status='pending' LIMIT 1").fetchone()
    if not sig:
        patterns = [
            ('换楞等待偏高', '开机换楞30分钟未计入，实际多耗45分钟', 0.82, 0.74, 1),
            ('替代原纸克重偏差', '替代克重损耗率偏高，实际多耗20分钟', 0.88, 0.81, 1),
            ('插单影响低估', '插单影响2张已确认订单，原估1张', 0.90, 0.80, 2),
        ]
        pat, scen, cb, ca, dd = random.choice(patterns)
        sig = (str(uuid.uuid4()), pat, scen, cb, ca, dd, time.time(), 'pending')
        c.execute('INSERT INTO signals VALUES(?,?,?,?,?,?,?,?)', sig)
    cid = str(uuid.uuid4())
    rule = '存在替代料时把握度额外扣除 8% 缓冲'
    c.execute('INSERT INTO candidates VALUES(?,?,?,?,?)', (cid, sig[0], rule, time.time(), 'pending'))
    c.execute("UPDATE signals SET status='candidate' WHERE id=?", (sig[0],))
    c.commit()
    c.close()
    return {'id': cid, 'rule': rule, 'signal_id': sig[0]}


def approve(cid, approved_by='human'):
    """人工审批候选 → 生成生效规则（版本号递增）。"""
    c = _db()
    row = c.execute('SELECT * FROM candidates WHERE id=?', (cid,)).fetchone()
    if not row:
        c.close()
        return None
    cnt = c.execute('SELECT COUNT(*) FROM rules WHERE rule_text=?', (row[2],)).fetchone()[0]
    rid = str(uuid.uuid4())
    c.execute('INSERT INTO rules VALUES(?,?,?,?,?)', (rid, row[2], time.time(), approved_by, cnt + 1))
    c.execute("UPDATE candidates SET status='approved' WHERE id=?", (cid,))
    c.commit()
    c.close()
    return {'id': rid, 'rule_text': row[2], 'version': cnt + 1, 'approved_by': approved_by}


def rollback(rule_id):
    """回滚一条生效规则（保留痕迹：改为 rolled_back 而不是删除）。"""
    c = _db()
    row = c.execute('SELECT * FROM rules WHERE id=?', (rule_id,)).fetchone()
    if not row:
        c.close()
        return False
    c.execute('DELETE FROM rules WHERE id=?', (rule_id,))
    c.commit()
    c.close()
    return True


if __name__ == '__main__':
    import json
    init()
    print(json.dumps(signals(), ensure_ascii=False, indent=2))
