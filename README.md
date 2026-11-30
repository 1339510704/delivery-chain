# 交付链（Delivery Chain）

**纸箱厂交期答复智能体团队** —— 把"能不能接、哪天交"从 1–3 天压缩到 10 分钟。

openJiuwen 智能体创新大赛复赛作品。销售问交期时，7+1 个 Agent 协同跑完校验、商务、价格、物料、排程、答复，生成带前提条件和把握度的交期答复单；遇到插单等异常，通过 HOTS（人在回路）让计划专员做有代价的决策；每次偏差进入 RSI 闭环沉淀为规则。

## 快速开始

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

| 入口 | 内容 |
|---|---|
| 选择询单 → 生成交期答复单 | 左侧 7+1 Agent 协同消息流；右侧最早/最可能/最晚、把握度、前提条件、触发条件、风险项、瓶颈机台甘特图 |
| HOTS 人在回路决策 | 点「模拟急单插入」，异常 Agent 给出影响范围和三个选项（加价保交期／降级排队／拒单），计划专员选择后生成 V2 答复单 |
| HOTS 节点2/3 | 「确认替代料」「确认夜班补产」，覆盖缺料与故障恢复场景 |
| RSI 自演进闭环 | 识别偏差信号 → 生成优化候选 → 审阅通过生效，规则写入 `evolutions.json` 并**真实影响把握度计算**（扣 8%），全程可追溯 |
| 外部系统对接 | `src/mcp_server.py` 提供标准 MCP 端点，ERP/CRM/外部 Agent 可直接调 3 个业务工具 |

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

## 测试

```bash
# 91 项端到端测试（需服务在 5000 端口运行），覆盖：
# 组件状态 / 多订单答复 / 3 个 HOTS 决策分支 / V2 答复单 /
# RSI 全流程 / MCP 真实调用 / 异常场景 / 业务规则符合性
python tests/test_suite.py
```

独立验证脚本在 `tests/` 目录。

## 目录结构

```
.
├── src/            Web Demo（Flask + 前端 + 排程引擎 + 模拟数据）
├── agents/         8 个 Agent 定义 + paper-box-scheduling 技能包
├── docs/           技术方案 v3
└── demo/           Demo 脚本
```

## 数据说明

全部为模拟数据，不含任何真实客户、订单、价格或个人信息。

## 许可

Apache-2.0，详见 LICENSE。第三方依赖声明见 THIRD_PARTY_NOTICES.md。
