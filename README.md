# 交付链（Delivery Chain）

**纸箱厂交期答复智能体团队** —— 把"能不能接、哪天交"从 1–3 天压缩到 10 分钟。

openJiuwen 智能体创新大赛复赛作品。销售问交期时，7+1 个 Agent 协同跑完校验、商务、价格、物料、排程、答复，生成带前提条件和把握度的交期答复单；遇到插单等异常，通过 HOTS（人在回路）让计划专员做有代价的决策；每次偏差进入 RSI 闭环沉淀为规则。

## 快速开始

**Windows**：双击 `启动Demo.bat`（自动找 Python、装依赖、启动并打开浏览器）。
**Linux / macOS**：`bash start.sh`。**Docker**：`docker build -t delivery-chain . && docker run -p 5000:5000 delivery-chain`。

手动启动：
```bash
# 1. 安装依赖（仅 Flask，排程算法零第三方依赖）
pip install -r requirements.txt

# 2. 启动 Web Demo
python src/app.py

# 3. 浏览器打开
http://localhost:5000

# 4.（可选）外部系统对接：MCP Server
python src/mcp_server.py       # http://localhost:5001/mcp
```

命令行版本（不启动 Web 服务）：

```bash
cd agents/skills/paper-box-scheduling/scripts
python run_demo.py --order 20261100187
python run_demo.py --selftest
```

要求 Python 3.10+，无需 GPU，无需外部数据库。

## Demo 看什么

Web 端是一个 8 视图的生产运营工作台（左侧导航），不是单页演示：

| 视图 | 内容 |
|---|---|
| 工作台总览 | 准时率、累计延误、瓶颈机台负荷、算法优化效果对比（人工 EDD vs 模拟退火）、待办、交期风险清单 |
| 订单中心 | 订单池（本系统 / SAP 来源）、状态、优先级；从 SAP 拉单、一键生成答复单 |
| 交期答复单 | 7+1 Agent 协同消息流；**本次任务规划（动态 DAG、跳过理由、上下文引用）**；三档交期、把握度构成、前提与触发条件、机台排程 |
| 排程与产能 | 工序级机台甘特（分钟精度、灰色段为换型）、目标函数与约束、人工 vs 算法序列对比、算法自解释 |
| 人在回路 HOTS | 插单 / 缺料 / 故障三节点，选项与代价；决策后出 V1→V2 对比、真实 MCP 调用结果、审计记录 |
| 自演进 RSI | 偏差信号 → 优化候选 → 人工审阅 → 规则生效；规则真实扣减把握度 8%，含 agent-memory 混合检索命中 |
| 生态组件 | 6 个 openJiuwen 组件的接入模式、配置、调用次数；「发起真实调用」现场验真；组件调用流水 |
| 集成与审计 | SAP 适配器配置（mock/odata/csv）、字段映射、拉单与回写、MCP 端点、全链路审计流水 |

排程不是查表：`src/engine/optimizer.py` 是工序级有限产能 + 模拟退火（6000 次迭代、seed 固定可复现），
同时输出人工基线对比与优化解释。演示数据下：总延误 11 天 → 6 天、换型 565 → 415 分钟、准时率 57% → 71%，
且已确认订单 0 延误（权重刻意做成 5 倍急单，算法不会拿老客户换指标）。

外部对接：`src/mcp_server.py` 提供标准 MCP 端点，ERP/CRM/外部 Agent 可直接调 3 个业务工具；
`integrations/sap_adapter.py` 走 SAP S/4HANA OData（`A_SalesOrder` 拉单、计划行回写），
本地用 `integrations/sap_mock.py` 模拟，可切真实网关。

## 界面

工作台总览（准时率、累计延误、瓶颈负荷、人工 vs 算法对比、交期风险清单）：

![工作台总览](demo/shots/dash.png)

交期答复单（三档交期 + 把握度构成 + 前提与触发条件 + Agent 协同流）：

![交期答复单](demo/shots/promise.png)

排程与产能（工序级分钟精度甘特、灰色为换型、目标函数与约束）：

![排程与产能](demo/shots/schedule.png)

生态组件（6 个 openJiuwen 组件的模式、配置与真实调用流水）：

![生态组件](demo/shots/eco_probe.png)

## 架构

```
订单 → 接单 → 商务 → 价格 → 物料 → 排程(RCCP粗排+细排) → 答复单
                                      ↓ 异常
                                  HOTS 人工决策 → 局部重排 → V2
                                      ↓ 偏差
                                  RSI 信号 → 候选 → 规则生效
```

三层解耦，LLM 只做识别/转换，排程算法 100% 确定性执行：

- **识别层**：LLM 把询价转成结构化 JSON
- **算法层**：RCCP 粗排 + 瓶颈细排，纯 Python 标准库，单订单 < 50ms
- **协同层**：多 Agent 编排、HOTS 升级、RSI 信号沉淀

## openJiuwen 生态使用

| 组件 | 仓库 | 本项目用法 | 当前模式 |
|---|---|---|---|
| agent-core | agent-core | `ToolCard + LocalFunction` 定义并 `invoke()` 调用 3 个业务工具 | **real_sdk** |
| agent-memory | agent-memory | `jiuwen_memory` 的 `add/search`，关键词+向量混合检索偏差信号 | **real_sdk** |
| JiuwenSwarm | jiuwenswarm | 7+1 Agent 团队契约、SKILL.md 规范加载 | **real_sdk** |
| agent-protocol | agent-protocol | MCP 工具调用协议，`mcp_server.py` 对外暴露标准端点 | **real_sdk** |
| agent-gateway | agent-gateway | Web Channel 的 E2A 消息封装（完整服务需 AgentServer） | local_fallback（契约层） |
| SkillHub | skillhub | SKILL.md frontmatter 规范校验（完整 Hub 需 MySQL+MinIO） | local_fallback（规范层） |

`/api/status` 如实报告每个组件的真实模式（`real_sdk` / `local_fallback`），不虚报。
组件缺失时自动降级到本地实现，Demo 单机可跑，接口不变。详见 `docs/外部系统对接指南.md`。

## 任务规划与上下文

`src/planner.py` 让 Leader 按订单特征动态规划执行链：新客户/大单加商务审批、多色或大单加价格测算、
物料风险展开 MRP、急单启用 HOTS 通道，并携带作用域、生效规则与历史答复引用。
不同订单生成不同 DAG，答复单页「本次任务规划」逐项展示执行步骤与跳过理由。

## 测试

```bash
# 120 项端到端测试（需服务在 5000 端口运行），纯 HTTP，不需要浏览器：
# 组件状态 / 多订单答复 / 3 个 HOTS 决策分支 / V2 答复单 / RSI 全流程 /
# MCP 真实调用 / 排程算法（退火、基线对比、换型建模、可复现、不牺牲已确认单）/
# SAP 拉单与回写 / 审计完整性 / 异常场景
python tests/test_suite.py
```

独立验证脚本在 `tests/` 目录。

## 目录结构

```
.
├── src/                Flask 主服务 + 静态前端（index.html / styles.css / app.js）
│   ├── engine/         排程引擎：RCCP 粗排、细排、模拟退火优化、答复单
│   ├── mcp_server.py   MCP 端点（:5001/mcp），供 ERP / CRM / 外部 Agent 调用
│   └── ojw_bridge.py   openJiuwen 组件接入层（真实优先、缺失降级、状态如实上报）
├── integrations/       SAP OData 适配器 + 本地 S/4HANA Mock
├── agents/             8 个 Agent 定义 + paper-box-scheduling 技能包
├── tests/              120 项端到端测试（纯 HTTP）
├── docs/               技术方案、外部系统对接指南
└── demo/               演示手册、Demo 脚本、权重标定实验、界面截图
```

## 数据说明

全部为模拟数据，不含任何真实客户、订单、价格或个人信息。

## 许可

Apache-2.0，详见 LICENSE。第三方依赖声明见 THIRD_PARTY_NOTICES.md。
