# -*- coding: utf-8 -*-
"""交付链 Demo 端到端测试套件（不依赖浏览器，纯 HTTP API）。"""
import json
import sys
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path

BASE = "http://127.0.0.1:5000"
PASS, FAIL = [], []


def call(path, data=None, method=None):
    body = json.dumps(data or {}).encode() if data is not None else None
    req = urllib.request.Request(
        BASE + path, data=body, method=method or ("POST" if data is not None else "GET"),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))


print("=" * 70)
print("交付链 Demo 端到端测试", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
print("=" * 70)

# T1 状态与组件
print("\n[T1] 服务状态与 openJiuwen 组件")
s, d = call("/api/status")
check("T1.1 状态接口 200", s == 200)
check("T1.2 至少 4 个组件真实 SDK", d.get("real_components", 0) >= 4,
      f"实际 {d.get('real_components')}/6")
modes = d.get("openJiuwen", {})
for k in ("agent_core", "agent_memory", "jiuwenswarm", "agent_protocol"):
    check(f"T1.3 {k} 为 real_sdk", modes.get(k, {}).get("mode") == "real_sdk")
check("T1.4 MCP 工具 3 个", len(d.get("mcp_tools", [])) == 3)
check("T1.5 Agent 团队 8 人(7+1)", len(d.get("agent_team", [])) == 8)
check("T1.6 Skill 规范校验通过", d.get("skill_spec", {}).get("valid") is True)

# T2 订单列表
print("\n[T2] 订单列表")
s, orders = call("/api/orders")
check("T2.1 订单接口 200", s == 200)
check("T2.2 有订单数据", len(orders) >= 5, f"共 {len(orders)} 张")
check("T2.3 含新询单", any(o["status"] == "new" for o in orders))

# T3 交期答复单（多订单）
print("\n[T3] 交期答复单 - 多订单场景")
for oid in ["20261100187", "20261100190"]:
    s, r = call("/api/order", {"order_id": oid})
    if s == 404:
        print(f"  [SKIP] {oid} 不存在")
        continue
    p = r.get("promise", {})
    check(f"T3.{oid} 答复单生成", s == 200 and bool(p))
    check(f"T3.{oid} 三日期齐全",
          all(k in p for k in ("earliest", "likely", "latest")),
          f"{p.get('earliest')}/{p.get('likely')}/{p.get('latest')}")
    check(f"T3.{oid} 日期递增",
          p.get("earliest", "") <= p.get("likely", "") <= p.get("latest", ""))
    check(f"T3.{oid} 把握度合理", 0 < p.get("confidence", 0) <= 1,
          f"{p.get('confidence'):.0%}")
    check(f"T3.{oid} Agent 消息流 10 条", len(r.get("flow", [])) == 10)
    check(f"T3.{oid} 甘特图有数据", len(r.get("gantt", [])) > 0)
    ch = r["flow"][0].get("channel", {})
    check(f"T3.{oid} Channel 封装含 msg_id", bool(ch.get("msg_id")))
    check(f"T3.{oid} Channel 协议为 e2a", ch.get("protocol") == "e2a")

# T4 不存在订单
print("\n[T4] 异常场景")
s, r = call("/api/order", {"order_id": "NOT_EXIST_999"})
check("T4.1 不存在订单返回 404", s == 404)
s, r = call("/api/order", {})
check("T4.2 空参数走默认订单", s == 200)

# T5 HOTS 插单 + 3 个决策分支
print("\n[T5] HOTS 人在回路 - 三决策分支")
s, ins = call("/api/insert", {"rush_order_id": "20261100190"})
check("T5.1 插单接口 200", s == 200)
check("T5.2 受影响订单非空", len(ins.get("affected_orders", [])) > 0)
check("T5.3 恰好 3 个决策选项", len(ins.get("options", [])) == 3)
opt_ids = [o["id"] for o in ins.get("options", [])]
check("T5.4 选项含加价/降级/拒单",
      set(opt_ids) == {"add_price", "delay", "reject"}, str(opt_ids))
for opt in opt_ids:
    s, dec = call("/api/decide", {"option_id": opt})
    check(f"T5.5 决策 {opt} 返回 200", s == 200)
    check(f"T5.6 决策 {opt} 有决策ID", bool(dec.get("decision_id")))
    mcp = dec.get("mcp_calls", {})
    check(f"T5.7 决策 {opt} 真实调用 3 个 MCP 工具", len(mcp) == 3)
    co = mcp.get("commit_order", {})
    check(f"T5.8 commit_order 记录正确选项", co.get("option") == opt, str(co.get("option")))
    cw = mcp.get("check_window", {})
    check(f"T5.9 check_window 返回交期窗口", bool(cw.get("window")))
    cl = mcp.get("check_load", {})
    check(f"T5.10 check_load 返回负荷率", 0 < cl.get("load", 0) < 1)

# T6 RSI 全流程
print("\n[T6] RSI 自演进闭环")
s, sig = call("/api/rsi/signals")
check("T6.1 信号接口 200", s == 200)
check("T6.2 初始有偏差信号", len(sig.get("signals", [])) >= 3)
check("T6.3 存储标记为 real_sdk", sig.get("storage") == "real_sdk", sig.get("storage"))
check("T6.4 混合检索有命中", len(sig.get("memory_hits", [])) > 0,
      f"命中 {len(sig.get('memory_hits', []))} 条")
s, det = call("/api/rsi/detect", {})
check("T6.5 识别候选生成", s == 200 and bool(det.get("id")))
s, sig2 = call("/api/rsi/signals")
pending = [c for c in sig2.get("candidates", []) if c["status"] == "pending"]
check("T6.6 候选进入待审", len(pending) > 0)
if pending:
    cid = pending[0]["id"]
    s, appr = call("/api/rsi/approve", {"candidate_id": cid})
    check("T6.7 审阅通过返回 200", s == 200)
    check("T6.8 规则文本非空", bool(appr.get("rule_text")))
    s, sig3 = call("/api/rsi/signals")
    check("T6.9 规则已生效", len(sig3.get("active_rules", [])) > 0)
s, bad = call("/api/rsi/approve", {"candidate_id": "NOPE"})
check("T6.10 无效候选返回 404", s == 404)

# T7 首页
print("\n[T7] 前端页面")
req = urllib.request.Request(BASE + "/")
with urllib.request.urlopen(req, timeout=10) as r:
    html = r.read().decode("utf-8")
    check("T7.1 首页返回 200", r.status == 200)
check("T7.2 首页含 8 个业务视图容器", all(k in html for k in
      ["v-dash", "v-orders", "v-promise", "v-schedule",
       "v-hots", "v-rsi", "v-eco", "v-integration"]))
# 页面已拆为 index.html + styles.css + app.js，前端逻辑在 app.js 里
req = urllib.request.Request(BASE + "/app.js")
with urllib.request.urlopen(req, timeout=10) as r:
    js = r.read().decode("utf-8")
check("T7.3 前端脚本可加载且含真实SDK标记", r.status == 200 and "真实 SDK" in js)
check("T7.4 页面含 HOTS 面板", "HOTS" in html)
check("T7.5 页面含 RSI 面板", "RSI" in html)

# T8 方案业务符合性：HOTS V2 答复单
print("\n[T8] 方案4 HOTS - 决策后 V2 答复单")
for opt in ["add_price", "delay", "reject"]:
    s, dec = call("/api/decide", {"option_id": opt})
    v1, v2 = dec.get("promise_v1"), dec.get("promise_v2")
    check(f"T8.1 {opt} 返回 V1", bool(v1))
    check(f"T8.2 {opt} 生成 V2", bool(v2) and v2.get("version") == "V2")
    check(f"T8.3 {opt} V2 有版本说明", bool(v2.get("version_note")))
    check(f"T8.4 {opt} 审计记录完整",
          dec.get("audit", {}).get("by") == "planner" and
          dec.get("audit", {}).get("channel") == "web")
    if opt == "add_price":
        check("T8.5 加价后把握度提升",
              v2["confidence"] > v1["confidence"],
              f"{v1['confidence']}->{v2['confidence']}")
    if opt == "delay":
        check("T8.6 降级后日期顺延", v2["likely"] > v1["likely"],
              f"{v1['likely']}->{v2['likely']}")

# T9 方案4 另两个 HOTS 节点
print("\n[T9] 方案4 HOTS - 缺料确认 / 故障恢复")
s, r = call("/api/hots/confirm_substitute", {"approved": True, "material": "120g→140g"})
check("T9.1 缺料确认接口 200", s == 200)
check("T9.2 缺料确认返回 V2 说明", "V2" in r.get("result", ""))
check("T9.3 缺料确认审计完整", bool(r.get("audit", {}).get("ts")))
s, r = call("/api/hots/apply_recovery", {"approved": True, "plan": "night_shift"})
check("T9.4 故障恢复接口 200", s == 200)
check("T9.5 故障恢复方案正确", r.get("plan") == "night_shift")
s, r = call("/api/hots/apply_recovery", {"approved": False})
check("T9.6 否决恢复方案", r.get("approved") is False)

# T10 方案5 RSI 规则真实影响计算
print("\n[T10] 方案5 - RSI 规则影响把握度")
s, r = call("/api/order", {"order_id": "20261100187"})
check("T10.1 答复单含 RSI 规则说明",
      any("RSI规则生效" in x for x in r["promise"]["risks"]),
      str(r["promise"]["risks"])[:120])
import pathlib
evo = pathlib.Path(r"E:\Desktop\Ai\04_参赛\华为创新智能体\delivery-chain\src\evolutions.json")
check("T10.2 EvolutionStore 文件存在", evo.exists())
if evo.exists():
    data = json.loads(evo.read_text(encoding="utf-8"))
    check("T10.3 evolutions.json 有版本记录", len(data) > 0, f"{len(data)} 条")
    check("T10.4 版本含状态与审批人",
          all(x.get("status") == "active" and x.get("approved_by") for x in data))

# T11 生产运营工作台（新增 8 视图对应的后端能力）
print("\n[T11] 工作台 / 排程算法 / 生态组件 / 集成审计")
s, d = call("/api/dashboard")
check("T11.1 工作台接口 200", s == 200)
check("T11.2 工作台含准时率与延误", d.get("on_time_rate") is not None
      and d.get("total_tardiness_days") is not None)
check("T11.3 工作台含瓶颈负荷", bool(d.get("bottleneck_load")))
check("T11.4 工作台含算法对比", bool(d.get("improvement", {}).get("total_tardiness_days")))

s, o = call("/api/schedule/optimize")
check("T11.5 排程接口 200", s == 200)
check("T11.6 用的是模拟退火", "模拟退火" in o.get("algo", {}).get("name", ""))
check("T11.7 输出 EDD 基线对比", bool(o.get("baseline", {}).get("metrics"))
      and bool(o.get("baseline", {}).get("sequence")))
check("T11.8 输出目标函数与人话解释",
      bool(o.get("algo", {}).get("objective")) and len(o.get("explain", [])) > 0)
check("T11.9 甘特含工序级起止时间", any(
      j.get("start_abs") is not None and j.get("end_abs") is not None
      for m in o.get("machines", {}).values() for j in m.get("jobs", [])))
check("T11.10 换型被建模（有 setup 记录）", any(
      j.get("setup_min", 0) > 0
      for m in o.get("machines", {}).values() for j in m.get("jobs", [])))
check("T11.11 算法不牺牲已确认订单换换型收益",
      o.get("metrics", {}).get("confirmed_tardiness_days", 0)
      <= o.get("baseline", {}).get("metrics", {}).get("confirmed_tardiness_days", 0),
      f"算法 {o.get('metrics', {}).get('confirmed_tardiness_days')} vs 人工 "
      f"{o.get('baseline', {}).get('metrics', {}).get('confirmed_tardiness_days')}")
s, o2 = call("/api/schedule/optimize")
check("T11.12 同参数结果可复现", o2.get("metrics", {}).get("cost") == o.get("metrics", {}).get("cost"))

s, cfg = call("/api/config")
check("T11.13 参数配置接口含排程参数", any("模拟退火" in x["v"] for x in cfg.get("scheduling", [])))
check("T11.14 参数配置接口含资源与工艺", bool(cfg.get("resources")) and bool(cfg.get("routing")))

s, e = call("/api/ecosystem")
check("T11.15 生态组件接口返回 6 个组件", len(e.get("components", [])) == 6)
check("T11.16 每个组件都带接入模式与配置项",
      all(c.get("mode") and c.get("config") for c in e.get("components", [])))
check("T11.17 真实组件数与状态一致",
      e.get("real_components") == sum(1 for c in e["components"] if c["mode"] == "real_sdk"))
s, pr = call("/api/ecosystem/probe", {"component": "agent_memory"})
check("T11.18 组件能被真实调用", s == 200 and pr.get("ok"))
s, pr2 = call("/api/ecosystem/probe", {"component": "jiuwenswarm"})
check("T11.19 团队契约校验可执行", bool(pr2.get("result", {}).get("team")))

s, it = call("/api/integration/status")
check("T11.20 SAP 适配器状态可查", s == 200 and bool(it.get("adapter", {}).get("mode")))
check("T11.21 字段映射表非空", len(it.get("field_map", {})) >= 8)
s, pull = call("/api/integration/sap/pull", {"top": 10})
check("T11.22 能从 SAP 拉取销售订单", s == 200 and pull.get("ok") and pull.get("count", 0) > 0)
check("T11.23 拉取结果字段已归一化",
      all(k in pull["orders"][0] for k in ("id", "customer", "product", "qty", "due")))
if pull.get("orders"):
    oid = pull["orders"][0]["id"]
    s, pu = call("/api/integration/sap/push", {"id": oid})
    check("T11.24 能把交期回写 SAP", s == 200 and pu.get("push", {}).get("ok"),
          str(pu.get("push", {}))[:120])
    check("T11.25 回写内容含三档交期",
          bool(pu.get("promise", {}).get("likely")) and bool(pu.get("promise", {}).get("latest")))
    s, od = call("/api/order", {"order_id": oid})
    check("T11.26 SAP 订单走同一套排程引擎",
          s == 200 and bool(od.get("promise", {}).get("confidence")))

s, au = call("/api/audit")
check("T11.27 审计流水有记录", s == 200 and au.get("count", 0) > 0)
check("T11.28 审计含 SAP 拉取与回写",
      any(x.get("kind") == "sap_pull" for x in au["items"])
      and any(x.get("kind") == "sap_push" for x in au["items"]))
check("T11.29 审计含人工决策",
      any(str(x.get("kind", "")).startswith("hots") for x in au["items"]))

# ---- T12 Leader 动态规划与上下文 ----
s, p1 = call("/api/order", {"order_id": "20261100187"})
check("T12.1 答复单带动态规划结果", s == 200 and bool(p1.get("plan", {}).get("steps")))
check("T12.2 规划含执行链 DAG", bool(p1.get("plan", {}).get("dag")))
check("T12.3 规划含跳过理由", "skipped" in p1.get("plan", {}))
check("T12.4 规划带上下文 scope",
      "scope" in p1.get("plan", {}).get("context", {}))
s, p2 = call("/api/order", {"order_id": "20261100190"})
if s == 200 and p2.get("plan"):
    check("T12.5 不同订单生成不同执行链",
          p1["plan"]["dag"] != p2["plan"]["dag"],
          f"{p1['plan']['dag']} vs {p2['plan']['dag']}")
root = Path(__file__).resolve().parent.parent
check("T12.6 提供 Windows 一键启动脚本", (root / "启动Demo.bat").is_file())
check("T12.7 提供 Linux/Mac 启动脚本", (root / "start.sh").is_file())
check("T12.8 提供 Dockerfile", (root / "Dockerfile").is_file())

# 汇总
print("\n" + "=" * 70)
print(f"结果: PASS={len(PASS)}  FAIL={len(FAIL)}")
if FAIL:
    print("失败项:")
    for f in FAIL:
        print("  -", f)
print("=" * 70)
sys.exit(1 if FAIL else 0)
