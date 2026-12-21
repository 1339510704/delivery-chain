# JiuwenSwarm / openJiuwen 集成

## 设计原则
交付链保留自身业务模型、交期规则、订单事件和企业连接器；JiuwenSwarm 提供 Agent 运行、会话入口、工具调用和多 Agent 协作能力。通过 MCP 把交付链业务能力暴露给 JiuwenSwarm，避免把企业业务逻辑耦合进某个Agent框架。

## 当前包已交付
- `mcp_server.py`：可通过 stdio 提供 `deliverychain.health`、`deliverychain.evaluate_inquiry`、`deliverychain.capabilities` 三个工具。
- `agents/manifest.json`：7+1 Agent 角色定义。
- `config/capabilities.json`：企业能力契约。
- 交付链本地Web工作台与REST API。

## 一键安装 JiuwenSwarm（Windows）
运行 `scripts/install_jiuwenswarm_windows.bat`。脚本会检查 Python 版本，创建独立虚拟环境并安装官方 PyPI 包 `workswarm`，然后运行 `jiuwenswarm-init`。安装完成后运行 `scripts/start_jiuwenswarm_windows.bat`，按官方流程打开 `http://localhost:5173`，在配置页设置模型供应商、API地址、模型名和密钥。

## MCP 注册
JiuwenSwarm 的 MCP 配置界面/配置文件格式可能随版本变化。请在 JiuwenSwarm 的 MCP 配置页添加 stdio server：
- Name: `deliverychain`
- Command: 当前项目虚拟环境 Python（或系统 Python）
- Args: 本项目绝对路径下 `integrations/mcp_server.py`
- 工作目录：项目根目录

若运行时无法定位项目根目录，请在启动参数中配置绝对路径并将工作目录设置为项目根目录。不要把 MCP 配置误认为已自动写入 JiuwenSwarm 用户目录。本包不擅自覆盖用户已有的 Swarm 配置。

## 飞书
JiuwenSwarm 官方支持飞书渠道。推荐由 JiuwenSwarm 负责飞书消息接入，交付链 MCP 负责业务工具。需要在飞书开放平台创建应用、配置机器人能力、事件订阅、权限和回调地址；公网回调通常需要可访问的HTTPS地址。若仅需通知，可在交付链“模型与飞书配置”页使用群自定义机器人Webhook测试。

## 真实集成验收
1. JiuwenSwarm能连接模型并正常对话。
2. MCP工具列表出现3个deliverychain工具。
3. 通过Agent调用 `deliverychain.evaluate_inquiry` 得到交期建议。
4. 通过飞书私聊/群聊发起任务，Agent调用MCP工具并回复。
5. 保留工具调用日志、人工审批与数据来源说明。

官方安装文档： https://github.com/openJiuwen-ai/jiuwenswarm/blob/develop/docs/en/InstallGuide.md
官方仓库： https://github.com/openJiuwen-ai/jiuwenswarm
