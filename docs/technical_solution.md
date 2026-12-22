# 核心技术方案

## 1. 总体设计

交付链采用“统一交付业务模型 + 能力目录 + 连接器路由 + Agent工具协作 + 确定性业务决策 + 事件/版本/审计”的架构。它不替代ERP或专业计划执行系统，而是管理跨系统交付决策和协同。

### 1.1 为什么不自己搭一套调度台

openJiuwen 生态里已经有 Web 工作台和 Agentic Hub。取舍是**不重造调度台**，把交付链做成跑在现有工作台上的业务能力：

| 常见做法 | 不这么做的原因 | 实际做法 |
|---|---|---|
| 自写 Agent 编排界面 | 评委看到又一个壳，反而看不出真用了 openJiuwen；6 天内自建的质量拼不过官方 | 用现有 Web 工作台承载 11 个业务视图（零构建、零第三方依赖） |
| 自实现工具调用与协议 | 生态已有 `ToolCard` / `LocalFunction` / MCP，重写既浪费又易与官方语义分叉 | 12 个业务工具全部注册成 openJiuwen `ToolCard`，通道字段如实写 `openjiuwen_toolcard` |
| 自建完整 Agent 运行时 | 生态运行时仍在演进，自研部分易被下一版冲掉 | 只做编排层（意图识别 → 拆工具计划 → 真执行 → 留痕），工具与协议层站在生态上 |

结果是：换一个业务系统只换连接器，编排层一行不用改；「Agent 调度」页看到的是真在调 openJiuwen 工具。

## 2. 关键业务对象

- DeliveryCase：询单或交付决策任务。
- Order：正式订单及客户、产品、数量、优先级。
- DeliveryDateSet：客户要求、原始承诺、当前承诺、计划、预计和实际日期。
- MaterialReadiness：库存、MRP净需求、采购与供应商确认状态。
- CapacitySnapshot：关键资源能力、日历、负荷和数据时间戳。
- DeliveryEvent：采购、生产、质检、入库、发运、运输和签收事件。
- DecisionVersion：原始、模拟、待审批、已批准、已下发和实际版本。
- ExceptionOption：异常措施、硬约束校验、交期/成本/稳定性影响及审批状态。

## 3. 统一能力目录与连接器

业务能力采用稳定命名，例如 `erp.order.read`、`erp.inventory.read`、`mrp.net_requirement.calculate`、`aps.capacity.check`、`aps.finite_schedule`、`mes.progress.read`、`wms.available_to_ship.read`、`tms.estimated_arrival.read`、`oa.workflow.start`、`bi.kpi.query`。REST/WebService、OData、SAP RFC、只读SQL、CSV/Excel、MCP和自定义插件可提供同一能力。

连接器返回统一结果结构：业务数据、来源系统、采集时间、数据新鲜度、真实/模拟/文件/降级模式、错误码和可重试标记。数据过期或关键字段缺失时，决策应降级、提示或阻断，不允许默默使用旧数据。

## 4. 交期决策引擎

决策顺序：

1. 校验订单、产品、工艺路线、数量和业务优先级。
2. 获取库存、MRP净需求、采购和供应商确认日期。
3. 获取关键资源能力、设备日历、冻结计划和已有APS结果。
4. 先检查硬约束：工艺、设备、物料、质量、冻结计划和授权边界。
5. 生成可行方案，比较交期、加急成本、换型、库存、设备负荷和计划稳定性。
6. 输出建议、风险、前提、数据来源和备选方案。
7. 经人工确认后形成承诺版本，再按权限走目标系统正式流程。

本地 DEMO 的现状（2026-12-20 融合后）：

- **真排程**：`engine/`（从旧仓库并入的确定性引擎）已接进 `POST /api/sap/schedule`，对生产订单跑工序级有限产能 + 模拟退火，输出三档交期与把握度。
- **排产对象**：生产订单（AFKO/AFPO）、计划订单（PLAF）、净需求（MDRS）；销售订单（VBAK/VBAP）只做 ATP 承诺，不排产。2026-12-20 从 SAP 300 测试机只读拉到生产订单 10、计划订单 10、净需求 6。
- **数据口径**：SAP 订单是 2018 历史数据，排程基准取演示周 2026-11-16，结果是算法相对结果，不是真实未来交期承诺。
- **透明演示规则**：`/api/decision` 仍保留，只演示交互、结果结构与风险解释，不代表生产级求解。
- **经验回写（RSI）**：`rsi.py` 走「偏差信号 → 规则候选 → 人工审批 → 生效规则 → 回写把握度」，Agent 不能自改规则，生效规则按文本去重。2026-12-20 实测：规则生效后同一订单把握度 0.75 → 0.67。回测环节未做。

## 5. 订单执行与事件驱动

订单确认后关联采购、到料、工单、报工、质检、入库、拣货、发运、运输和签收。事件应具备唯一标识、业务对象、来源、发生时间、接收时间和版本；生产实现需补齐幂等、重试、超时、补偿和断点恢复。MES预计完工或TMS预计到达变化触发风险分析，不自动修改客户承诺。

## 6. 异常方案优化

候选措施包括催交、替代料、调拨、外协、转机台、加班、拆批、改期和拒单。优化先满足硬约束，再在交期、成本、换型、库存、设备负荷和计划稳定性之间做多目标比较。Agent可提出候选，不得自行修改硬约束；写入必须走正式API/BAPI/OData/审批流程。

## 7. Agent与openJiuwen

7+1角色：总控、订单、物料、计划、生产、物流、风险方案、记忆审计。角色契约不等于运行时已部署。

openJiuwen 集成现状（2026-12-18 本机实测，详见 `docs/OPENJIWEN_STATUS.md`）：

- `app/ojw_bridge.py` 走真实 SDK：agent-core、agent-memory、JiuwenSwarm、agent-protocol 4 项为 real_sdk；agent-gateway、SkillHub 2 项在本机降级（重服务，未起 MySQL/MinIO/AgentServer）。
- 界面「Agent 协作」页逐项显示真实/降级状态，可点「核验」发起真实调用；REST 可查 `GET /api/ojw/status`、`POST /api/ojw/probe`、`POST /api/ojw/memory`。
- SDK 位于项目外 `<SDK 解压目录>\`，不计入作品代码量；本包不捆绑 openJiuwen 源码。
- 可独立运行的 MCP stdio 服务在 `integrations/mcp_server.py`，暴露 3 个工具：问交期 `deliverychain_ask`、直调工具 `deliverychain_call_tool`、工具目录 `deliverychain_list_tools`。三个工具全部转发到正在运行的工作台，不重新实现业务逻辑。返回的是 MCP 内容块，不只有文字：问交期附一张全过程时间线图，直调工具传 `chart=true` 附 RCCP 负荷图和甘特图（PNG，`app/charts.py` 用 Pillow 现画）。
- 可复用的生态资产：排程 Skill `agents/skills/paper-box-scheduling/`（自带 `run_demo.py --selftest`，已通过）。

未做到：大模型驱动的 7+1 多轮真实协作（需模型 Key）；JiuwenSwarm 与飞书渠道的端到端联调。

## 8. 飞书与多入口

本地Web为当前可运行入口。飞书群自定义机器人Webhook用于通知测试；完整交互式飞书机器人建议由JiuwenSwarm官方飞书渠道接入，再调用交付链MCP工具。需要应用凭证、权限、事件订阅和可访问回调地址。

## 9. 安全与审计

交付链限制Agent任务与动作，目标系统权限仍是最终授权。技术账号不得伪装员工；默认只读；写入逐项启用；不直接改业务数据库表。记录用户、Agent、工具、输入摘要、输出摘要、数据来源、时间、审批和执行结果。生产部署需补齐RBAC、密钥托管、脱敏、审计防篡改和租户隔离。

## 10. 当前实现与未完成项

已实现范围见 `docs/demo_feature_matrix.md`。外部条件和未完成项见 `docs/KNOWN_GAPS.md`。2026-12-20 融合后的实际状态以 `docs/V2_融合交付说明.md` 与 `docs/方案对照审计.md` 为准，测试结果见 `docs/TEST_REPORT.md`。不把 MCP 协议测试等同于 JiuwenSwarm 端到端集成，不把连接模板等同于企业生产连接，也不把演示规则或测试机算法结果等同于生产级 APS 承诺。
