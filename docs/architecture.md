# 系统架构设计

## 1. 设计目标
构建跨系统交付决策与协同平台。核心不是替换ERP，而是统一尚未拍板的交付决策：询单承诺、跨系统状态融合、异常方案比较、人工确认、全链路追溯。

## 2. 总体架构
```mermaid
flowchart TB
 U[Web / 飞书 / API] --> A[Agent协作层：JiuwenSwarm]
 A --> M[MCP业务工具层]
 M --> D[交付链业务中台]
 D --> C[统一能力目录与连接器路由]
 C --> E[ERP / MPS-MRP / RCCP-APS / MES / WMS / TMS / OA / BI]
 D --> S[事件、记忆、审计与指标]
```

## 3. 分层说明
- 交互层：Web工作台、飞书、REST API。
- Agent层：JiuwenSwarm负责会话、任务分解、协作和Skill；交付链维护业务角色定义和工具契约。
- 业务决策层：询单评估、承诺日期管理、异常方案比较、订单跟踪。
- 能力接入层：统一能力目录、连接器注册、健康检查、数据新鲜度和降级。
- 数据治理层：来源、时间、真实/模拟/文件/降级标记、事件、审计和版本。
- 企业系统层：ERP、MPS/MRP、RCCP/APS、MES、WMS、TMS、OA、BI/帆软。

## 4. 多Agent协作
总控Agent拆解任务；订单Agent识别订单与承诺；物料Agent核实齐套和MRP；计划Agent校验RCCP/APS；生产Agent读取MES；物流Agent读取WMS/TMS；风险与方案Agent生成备选措施；记忆与审计Agent沉淀偏差和工具轨迹。角色清单见`agents/manifest.json`。

## 5. 上下文与记忆
记忆分为会话上下文、订单事件、交付偏差案例、规则版本和审计轨迹。历史经验必须带适用工厂、产品、工艺、时间和来源，避免跨工厂错误套用。当前包提供事件和审计SQLite基础；agent-memory 真实 SDK 的写入与混合检索已接通（2026-12-18 实测，`POST /api/ojw/memory`）；偏差规则由 `rsi.py` 走人工审批后回写把握度。生产级长期记忆与自动沉淀未做。

## 6. 多模态设计
目标支持文本、表格、图片、语音/文件入口：图片/语音先转成结构化业务草稿，必须经用户确认再创建/更新业务对象。当前版本具备文本Web交互和CSV导入样例；图片/语音识别不是已完成能力，不应对外宣称。

## 7. 接口设计
REST API：
- 基础：`GET /api/health`、`GET/POST /api/orders`、`GET /api/orders/{id}`、`POST /api/orders/{id}/event`、`POST /api/decision`、`GET /api/connections`、`POST /api/connections/test`、`GET /api/capabilities`、`GET /api/audit`、`GET /api/agents`、`POST /api/chat`。
- SAP 真数据与真排程：`GET /api/sap/status`、`GET /api/sap/orders`（销售订单，仅ATP）、`GET /api/sap/production`（生产订单/计划订单/净需求）、`POST /api/sap/schedule`（真排程 → 三档交期）。
- RSI 经验闭环：`GET /api/rsi`、`POST /api/rsi/detect`、`POST /api/rsi/approve`、`POST /api/rsi/rollback`。
- openJiuwen：`GET /api/ojw/status`、`POST /api/ojw/probe`、`POST /api/ojw/memory`。
- 图表与可视化（2026-12-22 加）：`GET /api/chart/rccp`、`GET /api/chart/gantt`（均可加 `format=svg|png`）、`POST /api/chart/flow`（吃 `/api/agent/run` 返回的 steps，不重跑 Agent）、`GET /viz`（全过程可视化页）。

MCP工具见`integrations/mcp_server.py`。MCP 不只回文字：`deliverychain_ask` 附全过程时间线图，`deliverychain_call_tool` 传 `chart=true` 附 RCCP 负荷图和甘特图，走 MCP 协议的 image 内容块（PNG，`app/charts.py` 用 Pillow 现画，不依赖浏览器）。

## 8. openJiuwen使用位置
JiuwenSwarm为Agent运行入口，MCP为交付链业务能力边界。通过stdio MCP Server向Swarm提供交期评估、能力目录查询和健康检查；`app/ojw_bridge.py` 负责真实 SDK 桥接。具体版本安装与模型配置依赖官方发行版。当前状态：agent-core、agent-memory、JiuwenSwarm、agent-protocol 4 项 real_sdk，agent-gateway、SkillHub 2 项本机降级（2026-12-18 实测，详见 `docs/OPENJIWEN_STATUS.md`）；不宣称全部嵌入，也未完成 JiuwenSwarm 渠道端到端联调。
