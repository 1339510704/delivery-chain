"""校验交付链 MCP 能否被 WorkSwarm（JiuwenSwarm）真正加载并调用。

做的事和 WorkSwarm 自己启动时一模一样，不用起它的界面：

  1. 用 jiuwenswarm.common.config.get_mcp_servers() 读它真实的 MCP 配置
  2. 用 jiuwenswarm.common.mcp_config.build_mcp_server_config() 转成连接配置
  3. 用 openjiuwen 的 ToolMgr._create_client() 连上去
  4. list_tools -> call_tool(deliverychain_list_tools) -> call_tool(deliverychain_ask)

前置：交付链工作台要在跑（python app/server.py，默认 127.0.0.1:8765），
      config.yaml 的 mcp.servers 里要有 deliverychain 这一项。

两种跑法：
  # 用 WorkSwarm 自带的后端（它跑的是 bundled 版本，最接近用户实际环境）
  "D:\\WorkSwarm\\resources\\backend\\workswarm.exe" scripts\\check_jiuwenswarm_mcp.py

  # 用本机 pip 装的 jiuwenswarm（python 3.11+，要先装齐它的依赖）
  python scripts/check_jiuwenswarm_mcp.py

  报 `No module named 'ruamel'` 就是 pip 那套没装依赖，补一句
  `pip install ruamel.yaml` 即可；WorkSwarm 自带的后端不受影响。

注意：WorkSwarm 后端是窗口程序，stdout 抓不到，所以结果同时写一份 JSON 文件，
      路径见 --out，默认 %TEMP%\\jiuwen\\ws_integration.json。

退出码：0 全部通过；1 有一步失败（失败原因写在报告里）。
"""
import argparse
import asyncio
import io
import json
import os
import sys
import tempfile
import traceback

DEFAULT_OUT = os.path.join(tempfile.gettempdir(), "jiuwen", "ws_integration.json")


def _dump(obj, limit=1200):
    s = json.dumps(obj, ensure_ascii=False, default=str)
    return s if len(s) <= limit else s[:limit] + "...(截断)"


async def check(server_name, question):
    steps = []

    def add(name, ok, detail=None):
        steps.append({"step": name, "ok": bool(ok), "detail": detail})
        return ok

    try:
        from jiuwenswarm.common.config import get_mcp_servers
        from jiuwenswarm.common.mcp_config import build_mcp_server_config
        from openjiuwen.core.runner.resources_manager.tool_manager import ToolMgr
    except Exception:
        add("import", False, traceback.format_exc(limit=3))
        return steps

    servers = get_mcp_servers()
    add("read_config", True, [s.get("name") for s in servers])
    entry = next((s for s in servers if str(s.get("name", "")).strip() == server_name), None)
    if entry is None:
        add("find_entry", False, "配置里没有 %s（先在 WorkSwarm 的 mcp.servers 里登记）" % server_name)
        return steps
    add("find_entry", True, {k: entry.get(k) for k in ("name", "transport", "command", "cwd")})

    cfg = build_mcp_server_config(entry, resolve_node_launcher=True)
    if not add("build_config", cfg is not None, _dump(cfg)):
        return steps

    client = ToolMgr._create_client(cfg)
    try:
        if not add("connect", await client.connect()):
            return steps

        cards = await client.list_tools()
        names = [getattr(c, "name", "?") for c in (cards or [])]
        add("list_tools", bool(names), names)
        if not names:
            return steps

        add("call_list_tools", True, _dump(await client.call_tool("deliverychain_list_tools", {}, timeout=60), 600))

        r = await client.call_tool("deliverychain_ask", {"question": question, "actor": "workswarm"}, timeout=180)
        # openjiuwen 的 client 默认 include_image_content=False：image 块会被换成一句
        # 「[image content: ...]」占位符。这里如实记录返回类型，不假装拿到了图。
        add("call_ask", True, {"type": type(r).__name__, "len": len(r) if isinstance(r, str) else None,
                               "full": r})
    except Exception:
        add("call_ask", False, traceback.format_exc(limit=5))
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass
    return steps


def main():
    ap = argparse.ArgumentParser(description="校验 WorkSwarm 能否加载并调用交付链 MCP")
    ap.add_argument("--server", default="deliverychain", help="MCP 服务器名，默认 deliverychain")
    ap.add_argument("--question", default="新叶饮料 8 万只箱子下周三能交吗", help="用来试 ask 的问句")
    ap.add_argument("--out", default=DEFAULT_OUT, help="报告 JSON 落盘路径")
    args = ap.parse_args()

    steps = asyncio.run(check(args.server, args.question))
    ok = all(s["ok"] for s in steps) and any(s["step"] == "call_ask" for s in steps)

    for s in steps:
        mark = "OK  " if s["ok"] else "FAIL"
        print("[%s] %s  %s" % (mark, s["step"], _dump(s["detail"], 300) if s["detail"] is not None else ""))
    print("\n结论：%s" % ("全部通过" if ok else "有步骤失败，看上面的 FAIL"))

    try:
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        with io.open(args.out, "w", encoding="utf-8") as f:
            json.dump({"ok": ok, "steps": steps}, f, ensure_ascii=False, indent=2, default=str)
        print("报告已写：%s" % args.out)
    except Exception:
        pass
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
