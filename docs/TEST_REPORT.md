# 测试报告

> **2026-12-22 最新状态**
> - 单元测试 `python -m unittest discover -s tests`：**140/140 通过**（2026-12-22 实测，31.5 秒）。
>   构成：平台 6 + SAP 连接器 4 + RSI 4 + 任务引擎 8 + 业务执行闭环 12 + Agent 层 28 + OA 连接器 19
>   + **理论层 24**（`tests/test_theory.py`：蒙特卡洛 17 + 排队论 7）
>   + **插单三方案 12**（`tests/test_scenarios.py`）
>   + **CP-SAT 下界 9**（`tests/test_cpsat.py`：建模正确性 4 + 与退火对比 5）
>   + **图表层 12**（`tests/test_charts.py`：排版不叠字/不出界/不重位 3 + 格式合法 3 + 内容完整 3 + MCP 图片块 3）。
> - **MCP 返回图片实测**（2026-12-22，stdio 真跑一遍）：`deliverychain_ask` 返回
>   `content=['text','image']`，`isError=false`，意图 `delivery_date`、2 个工具全成功、
>   PNG 95,785 字节；`deliverychain_call_tool` 传 `chart=true` 返回 `['text','image','image']`
>   （RCCP 92,719 字节 + 甘特 93,947 字节）。图走 `app/charts.py` 的 Pillow 后端，不依赖浏览器。
> - **CP-SAT 最优性验证**（2026-12-22 实测，演示 7 单 / 5 台瓶颈机台）：
>   perm 模式 CP-SAT 证到最优值 **2136.712**，模拟退火成本 **2136.7** → **gap 0.00%**，
>   即退火解就是该解空间的全局最优（不是"接近"）。
>   relaxed 模式（允许每台机台独立排序）最优 **1036.638**，说明排列表示本身让掉 51.5% 成本空间。
>   求解耗时：perm 6.5 秒 / relaxed 3.3 秒，均 `status=OPTIMAL`。
> - 端点冒烟（2026-12-21 实测，新端口独立启动）：`/api/health`、`/api/orders`、`/api/tasks`、`/api/tasks/<id>`、`/api/events`、`/api/closure/changes`、`/api/closure/change/<id>`、`/api/agents`、`/api/capabilities`、`/api/connections` 全部 200；`POST /api/tasks` 201；`POST /api/closure/plan` 201、`apply` 200、`rollback` 200。
> - **Agent 调度层实测**：
>   - 工具总数 **14 个**（2026-12-22 加 `engine_insert_scenarios`、`engine_explain_redline` 两个引擎工具）。
>     2026-12-22 直接逐工具构造 ToolCard + LocalFunction 验证：**14/14 全部绑定成功**。
>   - `scripts/smoke_tools.py`（2026-12-21，本机已配 `config/sap.json`、`config/oa.json` 凭证）：
>     当时 12 个工具逐个真调，SAP 5 个 + OA 4 个全部 `mode=real`、通道 `openjiuwen_toolcard`；
>     不存在的工具被正确拦截（`mode=rejected`）。
>   - **注意：本仓库只带 `config/*.example.json`，不带真实凭证。** 新克隆的环境跑
>     `smoke_tools.py` 时 SAP/OA 会按设计返回 `mode=degraded`（提示未配置 ashost），
>     编排层自动切到 `local_*` 演示工具——这是预期行为，不是故障。
>   - 两个新引擎工具 2026-12-22 实测：
>     `engine_explain_redline` 返回「85% → 5.67 倍等待膨胀、有效利用率 78.2%」；
>     `engine_insert_scenarios`（3 万只插单）返回 Pareto 前沿 `[A, C]`，A 推迟 1 天 0 元 / C 丢单 10500 元。
>   - `scripts/smoke_agent.py`：5 个真实问题全部走对意图并真调工具 —— 交期（查生产订单→跑排程，三档 11/16、11/16、11/17，把握度 0.75）、连通（SAP+OA 都通，OA userid 2433）、缺料（MDRS 6 条）、OA 流程（《38 集团-领料流程》当前节点「归档」，发起人 王丽华，4 节点 333 字段）、把握度（0.75）。
>   - `scripts/verify_dispatch_ui.py`：真浏览器打开「Agent 调度」页，点「测连通」→ 渲染出 2 步调度链路 + 中文答复，页面无 JS 报错。
>   - 新端点全部 200：`/api/agent/capabilities`、`/api/agent/tools`、`/api/agent/calls`、`/api/oa/status`、`/api/oa/workflow?requestid=12345`；`POST /api/agent/run` 返回完整编排结果。
>   - **启动耗时**：服务就绪 **1.7 秒**（2026-12-21 实测）。openJiuwen SDK 导入要 20~50 秒
>     （取决于磁盘缓存），已挪到后台线程；绑定完成后 `sdk_state` 从 `pending` 变 `ready`、
>     `bound=14/14`（2026-12-22 实测 14/14），之后工具调用 `transport=openjiuwen_toolcard`。
>     注意 `smoke_tools.py` 不等待后台线程，冷启动第一次跑会显示 `bound=0`，属脚本时序问题。
>   - **模块实例一致性**：`TestModuleIdentity` 用 `assertIs` 比对象身份，确认 `agent_runtime` 与测试共用同一份 `tool_registry`（工具目录 / SDK 绑定表 / 调用日志三个容器）。这条防的是「两份模块各记各的状态」——症状是 capabilities 报 pending 但工具其实已经走 ToolCard。
>   - **地址栏路由**：8 个 `#page` 直达对应视图、刷新保持当前页、无 JS 报错（`scripts/verify_routes.py`）。
>   - **逐页 UI 体检**：11 个视图无横向溢出、无元素超界、无小于 11px 的字、列表容器都有内容（`scripts/audit_pages.py`）。
> - 稳定性：**30 分钟持续运行实测通过**（2026-12-21 11:02:30–11:32:30，V3 架构复测，`scripts/stability_test.py`）：
>   719 轮 × **14 个核心端点** = **10066 次请求，全部成功，失败 0，成功率 100%**；
>   延迟 p50 11ms / p95 162ms / p99 440ms，最慢一轮 8021ms（无失败、无超时）。
>   端点覆盖：健康 / 订单 / 连接 / 能力目录 / Agent 清单 / 任务 / 事件 / 执行闭环 / Agent 能力 / Agent 工具 / Agent 调用日志 / RSI / 审计 / 询单决策。
>   报告文件：`data/reports/stability_20261221_113230.json`。
>   （上一版 2026-12-21 01:27–01:57 跑的是 10 个端点、7810 次请求，同样 100% 成功；V3 加了 Agent 层后端点数增加到 14 个。）
> - 2026-12-20 实测（详见 `V2_融合交付说明.md`）：SAP 300 测试机只读拉到生产订单 10、计划订单 10、净需求 6；`POST /api/sap/schedule` 对生产订单跑真排程出三档交期；RSI 规则生效回写把握度 0.75 → 0.67；compileall、JS 语法、排程 Skill selftest 通过。
> - 下面 2026-12-18 的 10/10 与「SAP 阻塞 / VPN 未连」是当时状态，已被后续融合覆盖，保留作过程记录。

测试日期：2026-12-18（本机 Windows 10 + Python 3.13.2，v1.2.0 基础包 + 文件夹 4 改动）

## 环境
- OS：Windows 10 19045（本机）
- Python：3.13.2（`py -3` / `python` 实测可用；原 `run_windows.bat` 的裸 `python` 在本机是 WindowsApps 占位符，已修）
- 依赖：核心工作台零第三方依赖；本机已有 Flask 3.1.3 / mcp 1.26.0 / requests / pyodbc / openjiuwen 0.1.21 / workswarm 0.2.9（import 名 jiuwenswarm）
- Edge：本机 Edge 159 + CDP 9223，做了 UI 实测
- SAP：client 300 测试机 `sap-test.example.internal:8000`，**当前 VPN 未连，不可达**

## 本轮结果
- 自动化单元测试：**10/10 通过**（原 6 项 + 新增 SAP 连接器 4 项）
- Python compileall（app/connectors/integrations/scripts）：通过
- `scripts/doctor.py`：通过（Python 3.13.2，>=3.11）
- REST 冒烟：`/api/health`、`/api/orders`、`/api/capabilities`、`/api/connections`、`/api/agents`、`/api/audit`、`/api/decision`、`/api/connections/test` 全部 200
- 订单全流程：创建 → 加事件 → 查详情 → 审计记录，通过
- MCP：initialize / tools/list / tools/call 全部通过；**修复了中文 Windows 下 stdout 默认 GBK 导致 MCP 输出乱码的 bug**（已强制 UTF-8，按字节验证可正常 UTF-8 解码）
- 前端：`run_windows.bat` 实测能拉起服务，UI 加载正常，新增「SAP 联调自检」按钮实测返回如实状态
- SAP 联调：`scripts/sap_link_test.py` 实测返回「网络不可达」，如实反映 VPN 未连，不假报

## 本轮修复的问题
1. `tests/test_platform.py`、`integrations/mcp_server.py`：`read_text()` 未指定编码，中文 Windows 默认 GBK 报 `UnicodeDecodeError`。已加 `encoding='utf-8'`。
2. `integrations/mcp_server.py`：MCP stdio 输出默认 GBK，客户端按 UTF-8 解会乱码。已 `sys.stdout.reconfigure(encoding='utf-8')`。
3. `run_windows.bat`：本机裸 `python` 是 WindowsApps 占位符（不报错也不启动），改为 `python` 优先、`py -3` 兜底的探测逻辑，并用 CRLF + helper 脚本避免 cmd 解析坑。实测能启动。
4. 新增 `GET /api/sap/status` + 前端检测按钮，把 SAP 联调做成可点、可测、不假报的入口。

## 未执行 / 阻塞
- SAP 300 真机联调：**阻塞**。公司内网 `172.31.26.x` 需连 CorpLink/飞连 VPN；当前客户端已登录但 VPN 断开，服务停止且当前用户非管理员。连上 VPN 后按 `docs/SAP_联调说明.md` 可直接验证。
- JiuwenSwarm 端到端多 Agent 联调：本机已装 workswarm 0.2.9 / openjiuwen 0.1.21，但完整 channel CLI 缺 `agent_gateway` 等依赖，且需模型 API Key；未做端到端。
- 飞书 Webhook 真实推送：未提供真实 Webhook，未测。
- 演示视频：包内是录制脚本，尚无真实视频。
- Docker：本机未装，未验收。

以上结果只对当前本机环境和文件夹 4 的源码有效，不代表外部系统已连接或生产部署已验收。
