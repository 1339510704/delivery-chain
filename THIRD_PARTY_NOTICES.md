# 第三方依赖声明

作品主体代码（排程引擎、Agent 编排、交期答复算法、前端工作台）为团队原创，
使用 Apache-2.0 许可证。第三方源码不进入参赛仓库，运行时按需从公开渠道获取。

## 1. 运行依赖

| 依赖 | 版本 | 来源 | 许可证 | 在作品中的作用 | 占比 |
|---|---|---|---|---|---|
| Flask | 3.1.3 | PyPI | BSD-3-Clause | Web Demo HTTP 服务 | Demo 层，非核心算法 |
| Werkzeug | 3.1.6 | PyPI | BSD-3-Clause | Flask 依赖 | 间接依赖 |
| Jinja2 | 3.x | PyPI | BSD-3-Clause | Flask 依赖 | 间接依赖 |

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

Python 3.10+ 自带 `csv`、`dataclasses`、`datetime`、`sqlite3`、`json`、`argparse`、
`pathlib`、`http` 等，用于排程算法、数据存储与服务端实现。

## 4. 前端

原生 HTML / CSS / JavaScript，无前端框架、无构建工具、无第三方 CDN 资源。

## 5. 数据

订单、客户、价格、产能数据均为模拟数据，不含真实用户隐私或商业机密。
