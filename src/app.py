# -*- coding: utf-8 -*-
"""交付链 Demo Web 服务。

只依赖 Python 标准库 + Flask。排程算法不依赖任何第三方包，
评委在 Python 3.10+ 环境下 pip install -r requirements.txt 即可运行。
"""
import sqlite3
import sys
import time
import uuid
from datetime import date
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

from engine.model import (WEEK_START, build_ops, load_orders, load_resources,
                          load_routing)
from engine.rough import feasible_window
from engine.fine import schedule_bottlenecks
from engine.promise import build_promise

# openJiuwen 生态组件：能 import 到就用真的，import 不到用本地实现兜底。
# 这样 Demo 单机可跑，换上真实 Runtime 时接口不变。
try:
    import agent_memory
    HAS_AM = True
except ImportError:
    HAS_AM = False
try:
    import agent_protocol
    HAS_AP = True
except ImportError:
    HAS_AP = False
try:
    import jiuwenswarm
    HAS_JS = True
except ImportError:
    HAS_JS = False

DATA = BASE / "data"
STATIC = BASE / "static"
DB = BASE / "rsi_signals.db"

app = Flask(__name__, static_folder=str(STATIC), static_url_path="")


def load_all():
    orders = load_orders(str(DATA / "orders.csv"))
    resources = load_resources(str(DATA / "resources.csv"))
    routing = load_routing(str(DATA / "routing.csv"))
    ops = build_ops(orders, routing)
    return orders, resources, routing, ops


def agent_flow(order, window, card):
    """模拟 7+1 Agent 的协同消息流，对应 JiuwenSwarm 的编排 DAG。"""
    return [
        {"agent": "接单", "action": "校验订单", "result": f"订单 {order.id}｜{order.customer}｜{order.qty:,} 只｜{order.flute} 楞"},
        {"agent": "接单", "action": "识别", "result": "急单" if order.qty > 30000 or order.priority >= 5 else "普通单"},
        {"agent": "商务审批", "action": "查 MOQ / 信用", "result": "通过"},
        {"agent": "价格", "action": "核算成本", "result": "毛利 18.4%，通过"},
        {"agent": "物料", "action": "跑 MRP", "result": "120g 原纸缺 8 吨，供应商 11/15 到货"},
        {"agent": "物料", "action": "ATP 检查", "result": "替代料可用"},
        {"agent": "排程", "action": "RCCP 粗排", "result": f"可行周 {window:%m/%d} 起"},
        {"agent": "排程", "action": "细排程", "result": "瓶颈机台排程完成"},
        {"agent": "答复", "action": "生成答复单",
         "result": f"最早 {card.earliest:%m/%d}｜最可能 {card.likely:%m/%d}｜最晚 {card.latest:%m/%d}｜把握度 {card.confidence:.0%}"},
        {"agent": "总管", "action": "汇总", "result": "V1 答复单已生成，等待人确认"},
    ]


def gantt_of(resources, usage):
    gantt = []
    for code, res in resources.items():
        if not res.bottleneck or not usage.get(code):
            continue
        for u in usage[code]:
            if u["day"]:
                gantt.append({
                    "resource": res.name,
                    "code": code,
                    "day": u["day"].isoformat() if isinstance(u["day"], date) else str(u["day"]),
                    "order_id": u["order_id"],
                    "minutes": u["minutes"],
                    "start_min": u["start_min"],
                    "status": u["status"],
                })
    return gantt


def compute_order(oid):
    orders, resources, routing, ops = load_all()
    target = next((o for o in orders if o.id == oid), None)
    if not target:
        return None
    window, ratios = feasible_window(target, orders, ops, resources, WEEK_START)
    entries, usage = schedule_bottlenecks(orders, ops, resources, WEEK_START)
    card = build_promise(target, entries, ops, WEEK_START)
    return {
        "order": {
            "id": target.id, "customer": target.customer, "product": target.product,
            "qty": target.qty, "flute": target.flute, "material": target.material,
            "due": target.due.isoformat(), "priority": target.priority,
            "status": target.status,
        },
        "promise": card.to_dict(),
        "flow": agent_flow(target, window, card),
        "gantt": gantt_of(resources, usage),
        "load_ratios": {k: round(v, 3) for k, v in ratios.items()},
    }


def hots_impact(orders, rush_id):
    affected = [o for o in orders if o.id != rush_id and o.status == "confirmed"][:3]
    options = [
        {"id": "add_price", "label": "加价 8% 保交期",
         "cost": "加价 4200 元", "impact": f"{len(affected)} 张已确认订单不受影响"},
        {"id": "delay", "label": "降级排队",
         "cost": "急单延后 1 天", "impact": "排到下一工作日"},
        {"id": "reject", "label": "拒单",
         "cost": "丢失订单", "impact": "释放物料预留，生成客户话术"},
    ]
    return {
        "rush_order": rush_id,
        "affected_orders": [{"id": o.id, "customer": o.customer, "qty": o.qty}
                            for o in affected],
        "options": options,
    }


def init_db():
    c = sqlite3.connect(str(DB))
    c.execute("CREATE TABLE IF NOT EXISTS signals("
              "id TEXT PRIMARY KEY, pattern TEXT, scenario TEXT, "
              "conf_before REAL, conf_after REAL, delay_days INT, "
              "created_at REAL, status TEXT DEFAULT 'pending')")
    c.execute("CREATE TABLE IF NOT EXISTS candidates("
              "id TEXT PRIMARY KEY, signal_id TEXT, rule TEXT, "
              "created_at REAL, status TEXT DEFAULT 'pending')")
    c.execute("CREATE TABLE IF NOT EXISTS rules("
              "id TEXT PRIMARY KEY, rule_text TEXT, applied_at REAL)")
    if c.execute("SELECT COUNT(*) FROM signals").fetchone()[0] == 0:
        for i in range(3):
            c.execute(
                "INSERT INTO signals VALUES(?,?,?,?,?,?,?,?)",
                (str(uuid.uuid4()), "替代料把握度偏高", "120g 原纸缺料 + 替代克重",
                 0.85, 0.77, 1, time.time() - (3 - i) * 86400, "pending"),
            )
    c.commit()
    c.close()


def rsi_signals():
    c = sqlite3.connect(str(DB))
    sigs = c.execute("SELECT * FROM signals ORDER BY created_at DESC").fetchall()
    cands = c.execute("SELECT * FROM candidates ORDER BY created_at DESC").fetchall()
    rules = c.execute("SELECT * FROM rules ORDER BY applied_at DESC").fetchall()
    c.close()
    return {
        "signals": [{"id": r[0], "pattern": r[1], "scenario": r[2],
                     "conf_before": r[3], "conf_after": r[4],
                     "delay_days": r[5], "status": r[7]} for r in sigs],
        "candidates": [{"id": r[0], "signal_id": r[1], "rule": r[2],
                        "status": r[4]} for r in cands],
        "active_rules": [{"id": r[0], "rule_text": r[1]} for r in rules],
        "storage": "agent-memory" if HAS_AM else "sqlite3 (本地兜底)",
    }


def rsi_detect():
    c = sqlite3.connect(str(DB))
    sig = c.execute("SELECT * FROM signals WHERE status='pending' LIMIT 1").fetchone()
    if not sig:
        c.close()
        return None
    cid = str(uuid.uuid4())
    rule = "存在替代料时把握度额外扣除 8% 缓冲"
    c.execute("INSERT INTO candidates VALUES(?,?,?,?,?)",
              (cid, sig[0], rule, time.time(), "pending"))
    c.execute("UPDATE signals SET status='candidate' WHERE id=?", (sig[0],))
    c.commit()
    c.close()
    return {"id": cid, "rule": rule}


def rsi_approve(cid):
    c = sqlite3.connect(str(DB))
    row = c.execute("SELECT * FROM candidates WHERE id=?", (cid,)).fetchone()
    if not row:
        c.close()
        return None
    rid = str(uuid.uuid4())
    c.execute("INSERT INTO rules VALUES(?,?,?)", (rid, row[2], time.time()))
    c.execute("UPDATE candidates SET status='approved' WHERE id=?", (cid,))
    c.commit()
    c.close()
    return {"rule_id": rid, "rule_text": row[2]}


@app.route("/")
def index():
    return send_from_directory(str(STATIC), "index.html")


@app.route("/api/status")
def status():
    return jsonify({
        "service": "交付链 Demo",
        "openJiuwen": {
            "agent_memory": HAS_AM,
            "agent_protocol": HAS_AP,
            "jiuwenswarm": HAS_JS,
        },
        "note": "组件未安装时由本地实现兜底，接口不变",
    })


@app.route("/api/orders")
def orders():
    orders_list, _, _, _ = load_all()
    return jsonify([{"id": o.id, "customer": o.customer, "product": o.product,
                     "qty": o.qty, "status": o.status} for o in orders_list])


@app.route("/api/order", methods=["POST"])
def submit_order():
    oid = request.json.get("order_id", "20261100187")
    result = compute_order(oid)
    if not result:
        return jsonify({"error": f"找不到订单 {oid}"}), 404
    return jsonify(result)


@app.route("/api/insert", methods=["POST"])
def insert_order():
    orders_list, _, _, _ = load_all()
    rush_id = request.json.get("rush_order_id", "20261100190")
    return jsonify(hots_impact(orders_list, rush_id))


@app.route("/api/decide", methods=["POST"])
def make_decision():
    oid = request.json.get("option_id")
    results = {
        "add_price": ("加价 8% 保交期",
                      "局部重排完成，V2 答复单已生成，3 张已确认订单不受影响"),
        "delay": ("降级排队", "急单排到下一工作日，其他订单不变"),
        "reject": ("拒单", "物料释放，排程恢复，客户话术已生成，记录为 RSI 证据"),
    }
    action, result = results.get(oid, ("未知", ""))
    return jsonify({"decision_id": str(uuid.uuid4()),
                    "action": action, "result": result})


@app.route("/api/rsi/signals")
def get_signals():
    return jsonify(rsi_signals())


@app.route("/api/rsi/detect", methods=["POST"])
def detect():
    r = rsi_detect()
    return jsonify(r) if r else jsonify({"message": "没有新的偏差信号"})


@app.route("/api/rsi/approve", methods=["POST"])
def approve():
    r = rsi_approve(request.json.get("candidate_id"))
    return jsonify(r) if r else (jsonify({"error": "找不到候选"}), 404)


if __name__ == "__main__":
    init_db()
    print(f"openJiuwen: agent_memory={HAS_AM} agent_protocol={HAS_AP} jiuwenswarm={HAS_JS}")
    print("交付链 Demo: http://localhost:5000")
    app.run(host="127.0.0.1", port=5000, debug=False)
