# 交付链 DeliveryChain — DEMO 阶段完整交付包

**产品定位：跨系统的交付决策与协同平台。**

> ERP 管已经拍板的事，交付链管还没拍板的事。

交付链不替代 ERP、MPS/MRP、RCCP/APS、MES、WMS、TMS、OA 或 BI。它统一交付业务模型、交期承诺决策、跨系统协同、异常方案比较、版本管理、风险追踪与审计。

## 1. 本版本目标

这是面向 DEMO 展示、评审和后续联调的可运行候选版本。重点展示产品主线，而不是把初赛原型简单扩充：

1. **询单前决策**：评估能否接单、何时交、风险和代价，输出建议、依据、前提和备选方案。
2. **订单确认后跟踪**：围绕采购、物料、生产、仓储、运输、客户到货形成事件时间线。
3. **异常协同**：围绕催交、替代料、调拨、外协、转机台、加班、拆批、改期等形成候选方案；硬约束优先，关键动作需审批。
4. **跨系统连接**：以统一能力目录屏蔽厂商接口差异，支持多连接器、数据新鲜度、来源标记和降级策略。
5. **Agent 与工具**：提供 7+1 Agent 职责契约和 MCP stdio 工具服务，供 JiuwenSwarm 等运行时调用。
6. **飞书入口**：支持群机器人 Webhook 通知测试；交互式飞书 Agent 通过 JiuwenSwarm 官方渠道接入。
7. **治理与追溯**：区分真实、模拟、文件和降级数据；记录订单事件、调用审计和计划版本语义。

## 2. 当前可运行功能

- 本地 Web 工作台：交付总览、询单决策、交期决策引擎、订单跟踪、Agent 协作、系统连接、模型与飞书配置、调用审计。
- Python 标准库 HTTP 后端与 SQLite 本地数据库，启动时初始化演示订单。
- REST API：健康检查、订单列表/创建/详情、订单事件、交期规则评估、连接器状态、能力目录、Agent清单、审计。
- 透明规则演示评估（`/api/decision`）：给出建议完工日期、把握度、风险、解释、假设和备选方案。**只作交互与结构演示，不代表生产级 APS。**
- **真排程引擎**（`engine/`，2026-12-20 并入）：工序级有限产能 + 模拟退火，经 `POST /api/sap/schedule` 对生产订单输出三档交期与把握度。
- **SAP 300 测试机只读真数据**（2026-12-20 实测）：生产订单、计划订单、净需求来自真实 SAP 表（AFKO/AFPO、PLAF、MDRS），界面可点；销售订单只做 ATP 承诺，不排产。数据为 2018 历史订单、演示周基准，结果是算法相对结果。
- **RSI 经验闭环**（`rsi.py`）：偏差信号 → 规则候选 → 人工审批 → 生效规则 → 回写把握度（实测 0.75 → 0.67）。
- **openJiuwen 真实 SDK 桥接**（`app/ojw_bridge.py`）：4/6 real_sdk（agent-core、agent-memory、JiuwenSwarm、agent-protocol），界面「Agent 协作」页可逐项核验。
- 生态资产：排程 Skill `agents/skills/paper-box-scheduling/`（selftest 通过）。
- MCP stdio Server：问交期、直调工具、工具目录；**回的不只是文字，还带图**——问交期附全过程时间线，直调工具传 `chart=true` 附 RCCP 负荷图和甘特图，插单工具附三方案代价对比图（挤了谁、花多少、前沿在哪）（图片内容块，PNG 由 `app/charts.py` 用 Pillow 现画，不依赖浏览器和 matplotlib）。
- 全过程可视化页：`http://127.0.0.1:8765/viz`，一屏看完粗排负荷 → 工序级甘特 → Agent 真实调用链，换一句问句图跟着变。
- 图也长在业务页里：「交期决策引擎」页内嵌三张真图（粗排负荷 vs 85% 红线 / 工序甘特 / 插单三方案 Pareto 对比，插单可现场填数量试算），「Agent 调度」页跑完自动画全过程时间线。工作台支持 `?p=decision` 直接跳页。
- OpenAI 兼容模型 API 配置入口；飞书自定义机器人 Webhook 测试入口。
- Mock 连接器与 REST/OData、SAP RFC、只读 SQL、CSV 接入适配器/配置模板。

## 3. 启动

### Windows
双击 `run_windows.bat`，浏览器访问 `http://127.0.0.1:8765`。

### macOS / Linux
```bash
chmod +x run_mac_linux.sh
./run_mac_linux.sh
```
访问 `http://127.0.0.1:8765`。

基础工作台使用 Python 3.11+ 标准库，不要求先安装第三方 Python 包。关闭启动终端即可停止服务。运行前可执行 `python scripts/doctor.py` 检查环境。

## 4. JiuwenSwarm / openJiuwen

本包提供可独立运行的 MCP stdio Server 和工具契约。按 `integrations/JIUWEN.md` 安装 JiuwenSwarm、配置模型，并将 MCP Server 注册为工具。安装脚本需要网络和兼容环境；**本包没有捆绑 openJiuwen SDK 源码，也没有宣称已在用户目标电脑完成 JiuwenSwarm 端到端联调**。Agent 角色清单是职责契约，不等于完整 Swarm 运行时。

已接入 4 项真实 SDK（agent-core、agent-memory、JiuwenSwarm、agent-protocol）与 2 项本机降级，实测状态见 `docs/OPENJIWEN_STATUS.md`。

## 5. 飞书

- 当前可直接配置并测试飞书群自定义机器人 Webhook 通知。
- 完整交互式机器人入口需要在飞书开放平台创建应用、配置机器人权限、事件订阅、回调地址、Verification Token/Encrypt Key，并通过 JiuwenSwarm 飞书渠道连接本包 MCP 工具。
- 没有真实凭证和可访问回调环境时，不会显示“已连通”。

## 6. 企业系统连接

能力目录覆盖 ERP、MPS/MRP、RCCP/APS、MES、WMS、TMS、OA、BI/帆软等。连接器支持 REST/WebService、OData、SAP RFC（可选 PyRFC）、只读 SQL、CSV/Excel 扩展方式。真实接入需要企业接口文档、网络、账号和授权。写入必须走目标系统正式 API/BAPI/OData/审批流程；不直接修改业务数据库表。

## 7. 关键业务规则

- 客户要求交期、原始承诺交期、当前承诺交期、MPS计划日期、MRP物料需求日期、APS计划完工日期、MES预计完工日期、实际完工/入库/发货/客户到货日期分开管理。
- 供应商日期区分模型推算、供应商正式确认、采购人员人工确认。
- MES预计变化触发风险预警，不自动覆盖客户承诺。
- 计划版本区分原始、模拟、待审批、已批准、已下发、实际。
- Agent 可以提出建议，不得自行突破硬约束或绕过目标系统权限。

## 8. 测试

```bash
python -m unittest discover -s tests -v
python -m compileall -q app connectors integrations
python scripts/doctor.py
```

测试结果和未执行项见 `docs/TEST_REPORT.md`、`docs/KNOWN_GAPS.md`。

## 9. 目录结构

- `app/` 后端服务
- `web/` 前端工作台
- `integrations/` MCP 与 JiuwenSwarm 接入说明
- `connectors/` 连接器接口与适配器
- `agents/` 7+1 Agent 职责清单
- `config/` 能力目录、连接配置、模型/飞书示例
- `data/` 演示数据与本地运行数据库
- `docs/` 架构、技术方案、部署、功能矩阵、验收和空档
- `ecosystem/` openJiuwen 生态使用说明
- `presentation/` DEMO 答辩 PPT/PDF
- `demo/` 演示脚本与录屏清单
- `reference/initial_round/` 初赛材料与原型代码归档，仅供历史追溯，不作为当前产品功能依据

## 10. 赛事提交材料

目录按你提供的 DEMO 作品提交样例组织：README、架构、技术方案、部署、生态报告、答辩 PPT、demo 录制说明。真实演示视频需要在目标电脑录制后放入 `demo/`。最终上传字段、命名、文件大小和截止时间以赛事提交页面实时要求为准。

## 11. 完成度声明

本包是可运行 DEMO，不是已经完成企业生产部署的成品。当前真实完成项、外部依赖项和未完成项均列在 `docs/KNOWN_GAPS.md`。不要把 Mock 连接、配置模板、MCP 协议可用或 Agent 角色清单表述为企业系统真实连通或 JiuwenSwarm 全链路已验收。
