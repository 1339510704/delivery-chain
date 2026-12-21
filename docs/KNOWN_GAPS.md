# 当前完成度、外部条件与未完成项

本文件用于避免把设计、配置模板和模拟结果误报为已完成的真实集成。
最新状态日期：2026-12-21；单元测试：81/81 通过（2026-12-21 实测）。过程详见 `V2_融合交付说明.md`、`方案对照审计.md`、`长期任务与事件机制.md`。

## 已在本包实现

- 本地 Web 工作台（http://127.0.0.1:8765）、Python HTTP 服务、SQLite 演示数据。
- 订单创建/查询、订单事件时间线、审计记录。
- 透明规则询单评估和方案解释（`/api/decision`，演示算法，不代表生产 APS）。
- `engine/` 确定性排程引擎（工序级有限产能 + 模拟退火），经 `POST /api/sap/schedule` 对生产订单出三档交期与把握度（2026-12-20 并入）。
- `rsi.py` 经验闭环：偏差信号 → 规则候选 → 人工审批 → 生效规则 → 回写把握度（实测 0.75→0.67），生效规则按文本去重。
- SAP 300 测试机只读真数据：生产订单（AFKO/AFPO）、计划订单（PLAF）、净需求（MDRS），2026-12-20 实测拉到 10 / 10 / 6 条并上界面；销售订单（VBAK/VBAP）只做 ATP 承诺，不排产。
- openJiuwen 真实 SDK 桥接（`app/ojw_bridge.py`）：4 项 real_sdk（agent-core、agent-memory、JiuwenSwarm、agent-protocol）+ 2 项本机降级（agent-gateway、SkillHub），界面可逐项核验（2026-12-18 实测）。
- 生态资产：排程 Skill `agents/skills/paper-box-scheduling/`（selftest 通过）。
- 连接器配置目录、Mock/CSV状态检查、REST/OData/SAP RFC/只读SQL适配器代码；SAP ADT 只读连接器 `connectors/sap_adt.py`。
- MCP stdio JSON-RPC 服务，包含问交期、直调工具、工具目录 3 个工具。
- 模型 API 配置与调用入口；飞书群自定义机器人 Webhook 测试入口。
- 7+1 Agent 角色职责清单、产品/技术/部署/生态文档和答辩材料。
- `task_engine.py` 长期任务引擎：状态机 pending→running→waiting_human→done/failed，step_index 断点，trace 记录；进程中断后重启可恢复并从断点续跑（真停进程实测）。
- `event_watcher.py` 主动事件机制：每 60 秒扫描一轮，事件指纹去重，命中后自动生成任务，人工闸门不可自动越过。
- `business_closure.py` 业务执行闭环：变更单生成（BAPI_PRODORD_CHANGE / BAPI_PLANNEDORDER_CHANGE / BAPI_SALESORDER_CHANGE + 前置校验，缺参标不可执行）→ 人工审批执行（本地真写排期与审计）→ 可回滚（仅已执行可回滚），同一变更单不重复执行。
- `app/tool_registry.py` + `app/agent_runtime.py` Agent 调度层：SAP 和 OA 的能力统一封装成 **12 个 openJiuwen ToolCard 工具**（SAP 5 / OA 4 / 引擎 1），Agent 按意图自己决定调哪些、真执行、逐步留痕（工具/参数/耗时/真或降级）。编排两种方式：配了模型走 LLM function-calling，没配走确定性意图路由。server.py 端点已改为走工具层，不再直接 import 业务模块。
- `connectors/oa_e9.py` 泛微 E9 连接器：WorkflowService SOAP 真连 OA 测试机（oa-test.example.internal:8088），能查真流程（流程名/类型/发起人/当前节点/表单字段/流转日志）；审批只生成草稿，不自动提交。
- 演示视频已产出：`demo/demo_video.mp4`，179 秒 / 1080P / 中文配音 / 77MB，10 个场景全部用 SAP 真数据界面截图合成。
- 专家团资产：`agents/delivery-chain/`（官方 agent_group 规范，8 角色，71 项规则全过）+ SwarmSkill `agents/swarmskills/paper-box-scheduling-team/`（五文件、8 roles）。
- 自动化测试 **81/81 通过**（2026-12-21 实测：平台 6 + SAP 连接器 4 + RSI 4 + 任务引擎 8 + 业务执行闭环 12 + Agent 层 28 + OA 连接器 19）。

## 可配置，但需要用户或企业提供外部条件

| 项目 | 已提供 | 仍需外部条件 |
|---|---|---|
| JiuwenSwarm 端到端 | 安装脚本、MCP 工具服务、接入步骤、4 项真实 SDK 桥接 | 模型 Key、渠道端到端联调环境；7+1 多轮真实协作未演示 |
| 飞书通知 | Webhook配置与测试功能 | 有效群机器人Webhook |
| 飞书交互式机器人 | 渠道接入方案 | 飞书应用凭证、权限、事件订阅、可访问回调地址 |
| 大模型 | OpenAI兼容API配置入口 | 服务商API地址、模型名、密钥和网络 |
| SAP（生产环境） | ADT只读连接器 + 300 测试机实测（2026-12-20） | 企业生产系统授权账号、字段映射、写入授权 |
| MES/WMS/TMS/OA/BI/帆软 | 通用连接器模式和配置示例 | 各系统版本、接口文档、测试账号、网络白名单和字段映射 |
| 真实数据 | CSV/REST/SQL适配入口；SAP 300 测试机只读真数据 | 企业数据授权、数据字典、主数据映射和数据质量确认 |

## 尚未完成，不应对外宣称完成

1. JiuwenSwarm 渠道与本项目 MCP 的端到端联调和多 Agent 真实任务验收。
2. 生产级长期记忆与偏差案例自动沉淀/召回（agent-memory 真实 SDK 的 add/search 已可核验，自动沉淀未做）；RSI 的回测环节未做。
3. 全厂生产级 APS：当前已并入的是工序级有限产能 + 模拟退火引擎（2026-12-20），全厂多资源、与正式 APS 主链的合并回归未做；`/api/decision` 透明规则仅作演示。
4. 完整的异常优化求解器（催交、替代料、调拨、外协、转机台、加班、拆批、改期的硬约束校验与多目标比较）。当前界面/文档表达业务目标，不代表全部策略已落地。
5. 完整飞书交互机器人、事件回调、审批卡片和消息闭环。
6. 交期**真写回** SAP 并执行（需企业授权，且只能走正式 BAPI/OData）——未做，符合安全边界。当前做到的是「生成带完整 BAPI 参数与前置校验的写回单，待人工审批后由有权限账号执行」。
7. 任务执行是同步的（resume 在请求线程里跑完当前一段），没有异步 worker 队列、任务取消/超时回收、跨进程锁。
8. 事件源只读本机 CSV/SQLite，未接 SAP 实时推送或 MES 设备信号（接真数据只改三个 `_rule_*` 的取数部分）；通知/催料单只是草稿文本，未真发飞书/邮件。
9. 执行闭环界面「新建变更单」只做了生产订单改期一条动线，另两种动作（计划订单转单、承诺登记）需走 API 的 `action` 参数。
10. 企业级RBAC、多租户、密钥托管、分布式任务队列、高可用、自动补偿事务和生产监控。
11. OA 审批的**实际提交**（当前 `oa_build_approval_draft` 只生成草稿，不提交；真提交要人在 OA 确认）。
12. macOS 兼容性验收；Windows 10 + Python 3.13.2 已实测（2026-12-18 启动/界面/REST/MCP；2026-12-21 单元测试 79/79）。

## 历史初赛材料的处理

初赛材料和原型代码保留在 `reference/initial_round/`，只用于追溯项目来源。初赛中出现的行业假设、阈值、算法实现和指标，不自动成为当前平台的产品承诺。本版当前产品主线以跨系统交付决策与协同为准。
