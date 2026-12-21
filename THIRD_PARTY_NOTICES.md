# 第三方依赖声明

作品主体代码（排程引擎、Agent 编排、交期答复算法、前端工作台）为团队原创，
使用 Apache-2.0 许可证。第三方源码不进入参赛仓库，运行时按需从公开渠道获取。

## 1. 运行依赖

**核心工作台运行时不依赖任何第三方 Web 框架**（2026-12-21 核对）：
HTTP 服务用标准库 `http.server`，前端是原生 HTML/CSS/JS，数据落 SQLite，无 Node、无构建。
因此本作品没有 Flask / Werkzeug / Jinja2 依赖，早期材料里的这三项已不再成立。

以下是**可选增强**依赖，不装也能跑核心功能（见 `requirements.txt` 注释）：

| 依赖 | 版本 | 来源 | 许可证 | 在作品中的作用 | 是否必需 |
|---|---|---|---|---|---|
| mcp | 1.26.x | PyPI | MIT | 用官方 MCP SDK 做客户端接入（项目自带零依赖 stdio 版） | 可选 |
| requests | 2.34.x | PyPI | Apache-2.0 | REST / OData 连接器（标准库 urllib 也能跑） | 可选 |
| pyodbc | 5.3.x | PyPI | MIT | 只读 SQL 连接器 | 可选 |
| pyrfc | 3.x | SAP | Apache-2.0 | SAP RFC 通道，需 NetWeaver RFC SDK | 可选，默认不装 |

## 2. openJiuwen 生态组件

全部来自 openJiuwen 官方 GitHub 组织，均为 Apache-2.0。
本仓库**不包含这些组件的源代码**；运行时通过项目外目录与 `OJW_DEPS` 环境变量引入，
缺失时自动降级到本地实现。

| 组件 | 版本 | 来源 | 许可证 | 在作品中的作用 |
|---|---|---|---|---|
| agent-core | 0.1.21 | github.com/openJiuwen-ai/agent-core | Apache-2.0 | ToolCard + LocalFunction 工具注册与调用 |
| JiuwenSwarm | 0.2.9 | github.com/openJiuwen-ai/jiuwenswarm | Apache-2.0 | 7+1 Agent 团队契约与 SKILL.md 规范 |
| agent-memory | 官方发布版 | github.com/openJiuwen-ai/agent-memory | Apache-2.0 | RSI 偏差信号长期记忆与混合检索 |
| agent-protocol | 官方发布版 | github.com/openJiuwen-ai/agent-protocol | Apache-2.0 | MCP 端点协议约定 |
| agent-gateway | 官方发布版 | github.com/openJiuwen-ai/agent-gateway | Apache-2.0 | 仅使用契约定义，完整服务未启用 |
| SkillHub | 官方发布版 | github.com/openJiuwen-ai/skillhub | Apache-2.0 | 仅使用 SKILL.md 规范，完整 Hub 未启用 |

## 3. 标准库（无第三方许可）

Python 3.11+ 自带 `csv`、`dataclasses`、`datetime`、`sqlite3`、`json`、`argparse`、
`pathlib`、`http.server`、`hashlib`、`threading` 等，用于排程算法、长期任务与事件扫描、业务执行闭环、
数据存储与服务端实现。

## 4. 前端

原生 HTML / CSS / JavaScript，无前端框架、无构建工具、无第三方 CDN 资源。

## 5. 数据

订单、客户、价格、产能数据均为模拟数据，不含真实用户隐私或商业机密。
