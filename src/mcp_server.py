# -*- coding: utf-8 -*-
"""交付链 MCP Server —— 供外部系统（ERP/CRM/飞书/Jiuwenswarm）对接。

实现 MCP 2025-06-18 Streamable HTTP 的最小可用子集：
  POST /mcp  initialize      -> 协议协商
  POST /mcp  tools/list      -> 列出 3 个业务工具
  POST /mcp  tools/call      -> 真实调用（走 ojw_bridge 的 openJiuwen ToolCard）

外部系统只需一个 HTTP 端点即可调用交期能力，不需要装 Python 包。
启动：python mcp_server.py   （默认 127.0.0.1:5001）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from flask import Flask, jsonify, request

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

import ojw_bridge as ojw

app = Flask(__name__)

TOOLS = [
    {
        "name": "check_window",
        "description": "粗排：给订单号，返回最早可行窗口与瓶颈负荷率",
        "inputSchema": {
            "type": "object",
            "properties": {"order_id": {"type": "string", "description": "订单号"}},
            "required": ["order_id"],
        },
    },
    {
        "name": "commit_order",
        "description": "生成交期答复单：最早/最可能/最晚、把握度、前提条件",
        "inputSchema": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}},
            "required": ["order_id"],
        },
    },
    {
        "name": "check_load",
        "description": "查瓶颈机台未来一周负荷率，供外部系统判断能否插单",
        "inputSchema": {
            "type": "object",
            "properties": {"resource": {"type": "string", "enum": ["W1", "P1", "P2", "D1", "G1"]}},
            "required": ["resource"],
        },
    },
]


def _result(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": False}


@app.route("/mcp", methods=["POST"])
def mcp():
    d = request.get_json(force=True) or {}
    method = d.get("method")

    if method == "initialize":
        return jsonify({
            "jsonrpc": "2.0", "id": d.get("id"),
            "result": {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "delivery-chain-mcp", "version": "1.0.0"},
            },
        })

    if method == "notifications/initialized":
        return "", 204

    if method == "tools/list":
        return jsonify({"jsonrpc": "2.0", "id": d.get("id"),
                        "result": {"tools": TOOLS}})

    if method == "tools/call":
        params = d.get("params", {})
        name = params.get("name")
        args = params.get("arguments", {})
        if name == "commit_order":
            # 真实计算答复单（调用主引擎）
            try:
                from app import compute_order
                oid = args.get("order_id", "20261100187")
                r = compute_order(oid)
                if not r:
                    return jsonify({"jsonrpc": "2.0", "id": d.get("id"),
                                    "result": _result(f"订单 {oid} 不存在"),
                                    "error": None})
                p = r["promise"]
                text = (f"订单 {oid} 交期答复单：最早 {p['earliest']} / 最可能 {p['likely']} / "
                        f"最晚 {p['latest']}，把握度 {p['confidence']:.0%}，"
                        f"风险项 {len(p['risks'])} 条")
            except Exception as e:
                text = f"生成答复单失败: {e}"
        else:
            r = ojw.call_tool(name, args) if name in ojw.TOOL_NAMES else {"error": "unknown tool"}
            text = json.dumps(r, ensure_ascii=False)
        return jsonify({"jsonrpc": "2.0", "id": d.get("id"), "result": _result(text)})

    if method == "ping":
        return jsonify({"jsonrpc": "2.0", "id": d.get("id"), "result": {}})

    return jsonify({"jsonrpc": "2.0", "id": d.get("id"),
                    "error": {"code": -32601, "message": f"Method not found: {method}"}})


@app.route("/health")
def health():
    return jsonify({"status": "ok", "service": "delivery-chain-mcp",
                    "endpoint": "/mcp", "tools": [t["name"] for t in TOOLS]})


if __name__ == "__main__":
    print("交付链 MCP Server: http://127.0.0.1:5001/mcp")
    print("外部系统对接端点: POST /mcp  (initialize / tools/list / tools/call)")
    app.run(host="127.0.0.1", port=5001, debug=False)
