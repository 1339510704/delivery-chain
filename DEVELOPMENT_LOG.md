# 开发日志

记录方案与代码的关键迭代，用于原创性证明。所有日期为 2026 年。

## 11-26 · v1 原型

- 读取大赛说明与项目背景，确定方向：纸箱厂交期答复场景
- 实现领域模型（`model.py`）：订单、资源、工序、答复单数据结构
- 实现粗排（`rough.py`）：按瓶颈周能力算可行窗口，85% 负荷红线
- 实现细排（`fine.py`）：五类瓶颈机台按天排程，预留 8% 插单槽
- 实现交期答复单（`promise.py`）：最早/最可能/最晚 + 把握度 + 前提条件 + 触发条件
- 命令行入口 `run_demo.py`，输出 JSON 与静态 HTML

## 11-26 · v1 → v2 方案

- 读取 DeepSeek 对话中的竞争力分析与优化建议
- 新增 7+1 Agent 专家团定义（`agents/agents/`）
- 新增 `paper-box-scheduling` 技能包（`agents/skills/`）
- 产出 v2 技术方案与 Demo 脚本

## 11-30 · v2 → v3 方案

- 通读参赛 FAQ（20 页），逐项对齐硬性要求
- 去除方案的"VR/AR 味"，改为工程化表述
- 逐项对照 openJiuwen 生态 13 个组件，明确实际使用的 6 个及其接口
- 补齐开源交付清单、原创性证明、合规声明、DEMO 评审矩阵
- 落地时间线 W1–W4 对齐 FAQ 提交节点

## 11-30 · Web Demo 落地

- 修复 `app.py` 编码错误（GBK 误声明为 UTF-8）与语法错误
- 实现 Flask Web 服务：订单列表、交期答复、Agent 消息流、瓶颈甘特图
- 实现 HOTS 人在回路决策：插单影响分析、三选项、决策留痕
- 实现 RSI 自演进闭环：偏差信号 → 优化候选 → 规则生效，SQLite 持久化
- 实现前端工作台（`src/static/index.html`），原生 HTML/CSS/JS 无框架
- 补齐 README / LICENSE / 第三方依赖声明 / requirements
- Git 仓库初始化并提交

## 12-01 · openJiuwen 组件真实接入 + 业务闭环补全

- 下载并解压 `openjiuwen` 0.1.21 / `workswarm` 0.2.9 / `JiuwenMemory` 及依赖到项目外目录，
  逐个验证真实 import 与 SDK 调用（不把第三方源码放进交付仓库，避免第三方代码占比超标）
- 新增 `src/ojw_bridge.py` 生态接入层：真实 SDK 优先、缺失降级、状态如实上报
  - agent-core：`ToolCard + LocalFunction` 定义 3 个业务工具，`invoke()` 真实异步调用
  - agent-memory：`jiuwen_memory` 的 `add/search`，关键词+向量混合检索实测命中
  - JiuwenSwarm：7+1 Agent 团队契约，SKILL.md frontmatter 规范化
  - agent-protocol：MCP 工具协议层
  - agent-gateway / SkillHub：重服务组件走 E2A 消息契约 / SKILL.md 规范校验降级
- `/api/status` 如实报告 4/6 real_sdk，不虚报
- 补全方案第 4 章 HOTS 三个决策节点：插单、缺料确认、故障恢复；
  决策后真实生成 V2 答复单（把握度 85%→90%，日期顺延），带审计记录
- 补全方案第 5 章：EvolutionStore 写 `evolutions.json`；
  SkillCallOperator 在 `build_promise()` 中合并生效规则，替代料场景把握度真实扣 8%（85%→77%）
- 新增 `src/mcp_server.py`：标准 MCP 2025-06-18 端点，供 ERP/CRM/外部 Agent 对接，
  initialize / tools/list / tools/call 全部实测通过
- 新增 `docs/外部系统对接指南.md`、`demo/答辩与演示执行手册.md`
- 新增 `tests/test_suite.py`：91 项端到端测试全部通过，含业务方案符合性验证
- 测试中发现并修复：memory 种子数据不持久化、RSI 信号耗尽后无法再识别、规则重复扣减把握度等问题
