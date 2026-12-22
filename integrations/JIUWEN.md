# JiuwenSwarm / openJiuwen 集成

## 设计原则
交付链保留自身业务模型、交期规则、订单事件和企业连接器；JiuwenSwarm 提供 Agent 运行、会话入口、工具调用和多 Agent 协作能力。通过 MCP 把交付链业务能力暴露给 JiuwenSwarm，避免把企业业务逻辑耦合进某个Agent框架。

## 当前包已交付
- `mcp_server.py`：可通过 stdio 提供 `deliverychain_ask`（问交期）、`deliverychain_call_tool`（直调 14 个工具之一）、`deliverychain_list_tools`（取工具目录）三个工具。
- `agents/manifest.json`：7+1 Agent 角色定义。
- `config/capabilities.json`：企业能力契约。
- 交付链本地Web工作台与REST API。

## 一键安装 JiuwenSwarm（Windows）
运行 `scripts/install_jiuwenswarm_windows.bat`。脚本会检查 Python 版本，创建独立虚拟环境并安装官方 PyPI 包 `workswarm`，然后运行 `jiuwenswarm-init`。安装完成后运行 `scripts/start_jiuwenswarm_windows.bat`，按官方流程打开 `http://localhost:5173`，在配置页设置模型供应商、API地址、模型名和密钥。

## MCP 注册
在 JiuwenSwarm 的 MCP 配置页加一个 stdio server，或直接写进它的
`<用户目录>/.jiuwenswarm/config/config.yaml`（`command.mcp` / TUI 通道管理的就是这份，
是手工配置的事实源）：

```yaml
mcp:
  servers:
    - name: deliverychain
      enabled: true
      transport: stdio
      command: C:/Users/<用户名>/AppData/Local/Programs/Python/Python313/python.exe
      args:
        - E:/.../delivery-chain/integrations/mcp_server.py
      cwd: E:/.../delivery-chain
```

要点：

- `command` 要写**绝对路径**。JiuwenSwarm 加载前会用 `shutil.which(command)` 做一次静态预检，
  写 `python` 在 Windows 上容易命中应用商店的存根。
- `cwd` 必须是项目根目录，MCP 服务转发时要用到仓库内的 `data/`。
- 不要写 `${VAR}` 占位符，除非确实用了它的凭据库；写错会连不上且不报错。
- 不要把「已经写进配置」当成「已经在运行」：JiuwenSwarm 是在建会话时读这份配置的，
  改完要开新会话（或重启应用）才生效。

## 本机实测（2026-12-22）

不是「应该能连」，是在这台机器上真跑过。环境：

- WorkSwarm 桌面版装在 `D:\WorkSwarm\`，自带后端 `resources\backend\workswarm.exe`
  （frozen Python 3.11.15 / jiuwenswarm 0.2.11b1 / openjiuwen 0.1.22）。
- 注意这套是 **bundled 版本**，和 `pip install workswarm` 装到的 0.2.9 不是同一个版本。
  验集成要用 bundled 的，那才是用户实际在跑的代码。

复验命令（先启动交付链工作台，否则第 7 步会失败）：

```bat
python app\server.py
"D:\WorkSwarm\resources\backend\workswarm.exe" scripts\check_jiuwenswarm_mcp.py
```

`scripts/check_jiuwenswarm_mcp.py` 走的是 JiuwenSwarm 自己的代码路径：
`get_mcp_servers()` → `build_mcp_server_config()` → openjiuwen 的
`ToolMgr._create_client()` → `connect()` → `list_tools()` → `call_tool()`。
七步全过为通过，失败会指出是哪一步。

实测结果（7/7）：

```
[OK] read_config      配置里读到 deliverychain
[OK] find_entry       transport=stdio，command/args/cwd 都是绝对路径
[OK] build_config     生成 McpServerConfig，server_id=6d9dfbaebcd94004ba107581de879c56
[OK] connect          Stdio client connected successfully
[OK] list_tools       3 个：deliverychain_ask / deliverychain_call_tool / deliverychain_list_tools
[OK] call_list_tools  返回 12 个真实工具目录
[OK] call_ask         返回完整答复单（三档交期 + 把握度 + 调用了哪两个工具）
```

JiuwenSwarm 自己的运行日志 `~/.jiuwenswarm/logs/logs/run/jiuwen.log` 里留了同样的痕迹：

```
Stdio client connected successfully
Retrieved 3 tools from Stdio server
Calling tool 'deliverychain_ask' via Stdio with arguments: {'question': '新叶饮料 8 万只箱子下周三能交吗', 'actor': 'workswarm'}
Tool 'deliverychain_ask' call completed via Stdio
Stdio client disconnected successfully
```

### 一个必须知道的限制：JiuwenSwarm 默认不收图

`openjiuwen` 的 `McpServerConfig.include_image_content` 默认 `False`，而
`jiuwenswarm.common.mcp_config.build_mcp_server_config()` 没有把它暴露到配置项里。
结果是：MCP 服务返回的 `image` 内容块会被换成一句
`[image content: image/png, 127524 base64 chars]` 占位符，图等于没送到。

所以 `mcp_server.py` 在图片之外**另附一段纯文字链接**：

```
图表（客户端不显示内联图片时，直接打开这些地址）：
http://127.0.0.1:8765/api/chart/flow?format=png
```

在 JiuwenSwarm 里就把这个地址复制到浏览器看；在支持 image 块的客户端
（Claude Desktop 等）里则同时能看到图。这是客户端能力差异，不是服务端没画。

### 还没验证的一步

「让 JiuwenSwarm 的 Agent 自己决定去调 `deliverychain_ask`」需要它的网关服务在跑
（`ws://127.0.0.1:19001/tui`）+ 配好模型，本次没有启动那套服务，所以这一层没有实测证据。
上面验证的是「工具能被正确加载和调用」；模型会不会挑这个工具，取决于会话里怎么提问。
本包不把这一步写成已验证。

## 飞书
JiuwenSwarm 官方支持飞书渠道。推荐由 JiuwenSwarm 负责飞书消息接入，交付链 MCP 负责业务工具。需要在飞书开放平台创建应用、配置机器人能力、事件订阅、权限和回调地址；公网回调通常需要可访问的HTTPS地址。若仅需通知，可在交付链“模型与飞书配置”页使用群自定义机器人Webhook测试。

## 真实集成验收
1. JiuwenSwarm能连接模型并正常对话。
2. MCP工具列表出现3个deliverychain工具。
3. 通过Agent调用 `deliverychain_ask` 得到交期答复单。
4. 通过飞书私聊/群聊发起任务，Agent调用MCP工具并回复。
5. 保留工具调用日志、人工审批与数据来源说明。

官方安装文档： https://github.com/openJiuwen-ai/jiuwenswarm/blob/develop/docs/en/InstallGuide.md
官方仓库： https://github.com/openJiuwen-ai/jiuwenswarm
