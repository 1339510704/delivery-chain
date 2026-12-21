# 交付链 MCP 插件

把交付链挂到 JiuwenSwarm 上的最小接入件。配一行配置，就能在对话框里问交期。

## 它是什么

不是另一个工作台，是一个 **MCP server**。作用是让任何支持 MCP 的客户端
（JiuwenSwarm、Claude、其他 Agent 框架）能调交付链的排程能力。

定位很清楚：**算法是我们的，入口用人家的。**

## 只暴露 3 个工具

不是 12 个。工具一多，模型上下文里塞满了工具说明，真正的问题反而答不好。

| 工具 | 干什么 |
|---|---|
| `deliverychain_ask` | 一句话问交期，走真 Agent 编排（意图 → 工具计划 → 执行 → 汇总） |
| `deliverychain_call_tool` | 直调 12 个真工具之一，工具名用 list_tools 查 |
| `deliverychain_list_tools` | 取工具目录，按需取，不预占上下文 |

上下文里始终只有 3 个工具，底层工具再多也不涨。

## 关键设计：转发，不重新实现

所有调用都打到正在运行的交付链工作台（默认 `http://127.0.0.1:8765`）。

这意味着 MCP 客户端拿到的结果和界面看到的是**同一套**——同一份排程引擎、
同一批 SAP/OA 工具、同一个把握度算法。

早先版本在这里用简化公式估算交期（`days = 2 + qty//10000 + ...`），
和界面的三档交期对不上，一问就露馅，已废弃。

## 怎么配

```yaml
mcp:
  servers:
    - name: delivery-chain
      enabled: true
      transport: stdio
      command: python
      args: ["integrations/mcp_server.py"]
      env:
        DELIVERY_BASE: "http://127.0.0.1:8765"
```

完整片段见同目录 `config.example.yaml`。

**注意**：上面的字段名按官方 MCP 配置文档的写法给出。
不同版本可能有差异，安装后请以 `jiuwenswarm-init` 生成的 `config/config.yaml` 实际结构为准，
或者用 `/mcp list` 看是否注册成功。

## 怎么验

1. 先把工作台起来：`python app/server.py`（默认 8765 端口）
2. 起 MCP 客户端，输入 `/mcp list`，应该能看到 `delivery-chain`
3. 输入 `/mcp reload` 让它重新读配置
4. 问一句「新叶饮料 8 万只箱子下周三能交吗」

返回里会带 `steps`（真调了哪些工具、各自耗时、模式是 real 还是 local_demo）
和 `ui_url`（点开就是带甘特图的界面）。

## 图表怎么给

MCP 的返回里带 `ui_url`，比如 `http://127.0.0.1:8765/#promise`。
点开就是真界面，甘特图、三档日期卡、把握度拆解都在。

图表不在对话框里，但一步就到。官方还支持 MCP Apps（在聊天结果里直接渲染交互视图），
那是下一步的事，不是现在。

## 服务没起会怎样

不会崩，会给一句人话：

```
交付链工作台没在运行（http://127.0.0.1:8765 连不上）。先启动它再调这个工具：
  Windows：双击 run_windows.bat
  macOS/Linux：./run_mac_linux.sh
  或手动：python app/server.py
```

## 踩过的坑

- **中文 Windows 上 `sys.stdin` 默认是 GBK**。MCP stdio 协议要求 UTF-8，
  读进来的中文会被拆成非法字符，转发时直接崩。三个流（stdin/stdout/stderr）都要 reconfigure。
- 客户端可能送来编码错误的字符串，转发前要清掉孤立代理项，否则整个请求挂掉。

## 实现在哪

- `integrations/mcp_server.py`
