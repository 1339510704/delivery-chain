# 交付状态与空档（请评审/使用者据实阅读）

> **状态更新（2026-12-21）**：本文档原 2026-12-17 版（v1.2.0 基础包时期）里写的「原项目引擎/RSI 未合并、SAP 未连通、openJiuwen 仅说明未接入」等是当时状态，已分别被 2026-12-18 的 SDK 桥接和 2026-12-20 的融合覆盖，不再代表当前。
>
> 当前权威状态请读：`docs/V2_融合交付说明.md`、`docs/KNOWN_GAPS.md`、`docs/OPENJIWEN_STATUS.md`、`docs/TEST_REPORT.md`、`docs/方案对照审计.md`。

## 简况（2026-12-20 融合后）

- 工序级有限产能 + 模拟退火排程（`engine/`）、三档交期与把握度、RSI 经验闭环（实测 0.75→0.67）已并入并接主链路。
- **理论层（2026-12-22 并入）**：`engine/montecarlo.py` 把把握度从「0.95 减风险数」换成概率承诺——每道工序工时按对数正态扰动、原纸与插单槽按概率扰动，采样 4000 次，最可能=P50、最晚=P90、把握度=P(完工≤承诺日)；`engine/theory.py` 用 Kingman 公式给 85% 负荷红线数学依据；`engine/scenarios.py` 把插单三方案各排一遍、用 Pareto 支配只留前沿；`engine/cpsat_bound.py` 用 CP-SAT 给退火解定界（排列解空间 gap 0.00%）。
- **规则区分度（2026-12-24 修）**：替代料规则改按瓦楞层数判（五层及以上才有替代克重方案），命中范围 7/7 → 3/7；新客户规则改读 `customer_type` 列，商务审批节点真触发。两条各有单测锁着。
- SAP 300 测试机只读真数据已实测：生产订单 10、计划订单 10、净需求 6；销售订单只做 ATP 承诺不排产。
- openJiuwen 桥接：4 项 real_sdk（agent-core、agent-memory、JiuwenSwarm、agent-protocol）+ 2 项本机降级（agent-gateway、SkillHub），界面逐项可核验。
- 长期任务引擎（`task_engine.py`）：状态机 pending→running→waiting_human→done，人工闸门不可自动越过，进程中断后可从断点续跑（真停进程实测）。
- 主动事件机制（`event_watcher.py`）：每 60 秒扫描一轮，事件自动转任务，同一事件不重复触发。
- 业务执行闭环（`business_closure.py`）：变更单生成 → 审批执行 → 审计留痕 → 可回滚，SAP 写回单带完整 BAPI 参数与前置校验。
- **Agent 调度层（`app/agent_runtime.py` + `app/tool_registry.py`）**：SAP 和 OA 的能力统一封装成 14 个 openJiuwen ToolCard 工具，Agent 按意图自己决定调哪些、真执行、逐步留痕。换系统只换连接器，不动编排。详见 `Agent调度与工具层.md`。
- **OA 接入（`connectors/oa_e9.py`）**：泛微 E9 WorkflowService 真连测试机 oa-test.example.internal:8088，能查真流程（节点/发起人/表单字段/流转日志），审批只生成草稿不提交。
- 单元测试 **150/150 通过**（2026-12-24 实测：原 14 + 任务引擎 8 + 业务闭环 12 + Agent 层 28 + OA 连接器 19 + 理论层 24 + 插单 14 + CP-SAT 9 + 图表 12 + 规则区分度 10）。

## 仍未完成（不宣称完成）

见 `docs/KNOWN_GAPS.md` 的「尚未完成，不应对外宣称完成」一节。主要包括：JiuwenSwarm 渠道端到端联调、全厂生产级 APS、交期实际写回 SAP（当前为变更单待人工审批执行，未在测试机写入）、OA 审批实际提交（当前只生成草稿）、完整飞书应用机器人。

原 12-17 版本正文已备份到 `logs/doc-backup-20261221-jiaofulian-final/docs__DELIVERY_STATUS.md`（工作区 logs 下，不随提交包）。
