# Agent 调度与工具层（V3 架构）

> 2026-12-21 落地。这一版把 SAP 和 OA 从「后台 Python 直接取数」改成了「Agent 调工具」。

## 一、改之前是什么样，为什么要改

**之前**：`app/server.py` 里直接 `import production_pipeline` 取 SAP 数据，`ojw_bridge.py` 里那三个所谓的「Agent 工具」（`check_window` / `commit_order` / `check_load`）返回的是**写死的假数据**——`confidence: 0.85` 是硬编码在函数体里的常量。Agent 只是个展示用的壳，真正干活的是后台 Python。

问题有三个：

1. **没通用性**：换一个系统（比如把 SAP 换成另一家的 ERP），要改的是 server.py 里的业务代码，不是换个连接器
2. **不可审计**：谁在什么时候调了什么、花了多久、拿到的是真数据还是模拟值，看不出来
3. **经不起追问**：评委问「你说 Agent 调度，它到底调了什么」，答不上来

## 二、现在是什么结构

```
用户一句话
    │
    ▼
┌─────────────────────────────────────────┐
│  agent_runtime.py   Agent 编排层        │
│  ① 意图识别：这句话是要问交期、缺料、   │
│     还是 OA 审批？                      │
│  ② 拆计划：决定调哪些工具、什么顺序、   │
│     每个为什么调                        │
│  ③ 真执行：逐个调工具，每步留痕         │
│  ④ 汇总：把工具结果拼成中文答复         │
└──────────────────┬──────────────────────┘
                   │  tool_registry.invoke(name, args)
                   ▼
┌─────────────────────────────────────────┐
│  tool_registry.py   工具注册表          │
│  14 个工具，每个都是 openJiuwen ToolCard │
│  ┌─────────┬─────────┬───────────────┐  │
│  │ SAP 5 个│ OA 4 个 │ 引擎 3 个      │  │
│  └────┬────┴────┬────┴───────┬───────┘  │
└───────┼─────────┼────────────┼──────────┘
        │         │            │
        ▼         ▼            ▼
   sapcli    WorkflowService  engine/
   (真表)    SOAP (真流程)    (真算法)
```

**关键点：Agent 不知道底下是 SAP 还是 OA。** 它只知道「有个工具叫 `sap_query_production_orders`，接受 limit 参数」。换系统只换工具实现，编排层一行不用改。

## 三、14 个工具

| 工具 | 类别 | 干什么 | 真数据来源 |
|---|---|---|---|
| `sap_check_connection` | SAP | 连通自检 | ADT 服务 |
| `sap_query_production_orders` | SAP | 查生产订单 | AFKO + AFPO |
| `sap_query_planned_orders` | SAP | 查计划订单 | PLAF |
| `sap_query_net_requirements` | SAP | 查净需求 | MDRS |
| `sap_run_schedule` | SAP | 跑真排程出三档交期 | engine/ 模拟退火 |
| `oa_check_connection` | OA | 连通自检 | WorkflowService |
| `oa_get_user_id` | OA | 账号转 userid | getUserId |
| `oa_get_workflow` | OA | 查流程详情 | getWorkflowRequest |
| `oa_build_approval_draft` | OA | 生成审批草稿（不提交） | 上两项组合 |
| `engine_explain_confidence` | 引擎 | 拆解把握度 | engine/promise |
| `engine_insert_scenarios` | 引擎 | 插单三方案代价 + Pareto 前沿 | engine/scenarios（真跑三次排程） |
| `engine_explain_redline` | 引擎 | 85% 负荷红线的排队论依据 | engine/theory（Kingman 公式） |
| `local_query_demo_orders` | 引擎 | 查仓库自带演示订单 | data/orders.csv |
| `local_run_schedule` | 引擎 | 用演示订单跑真排程 | engine/ 同一套算法 |

每个工具都带 JSON Schema 参数定义，注册成 `openJiuwen ToolCard + LocalFunction`。**14 个全部绑定成功**，调用时 `transport` 字段会写 `openjiuwen_toolcard`，说明走的是官方 SDK 而不是自己模拟。

**最后两个是为什么加的**：SAP 测试机是内网地址，评委和外部试用者连不上。原来一进「Agent 调度」页，点什么都只会看到「未配置 SAP ashost」——演示不了任何东西。
现在没配 SAP 时，编排层自动切到这两个本地工具：订单读仓库自带的 `data/orders.csv`，排程跑的还是 `engine/` 那一套（工序级有限产能 + 模拟退火），出真三档交期。
返回里 `mode` 标 `local_demo`、`source` 写明「仓库自带演示订单，非 SAP 真表」，答复里也会说出来——**能演示，但不冒充真数据**。

## 四、编排有两种方式

| 方式 | 什么时候用 | 怎么决定调什么 |
|---|---|---|
| **LLM function-calling** | `config/model.json` 配了模型 key | 把工具 Schema 交给模型，模型返回 `tool_calls` |
| **确定性意图路由** | 没配模型（当前默认） | 关键词规则把话分到 7 类意图，每类有固定的工具链模板 |

**说清楚：没有模型时，规则版不是"假 AI"。** 它是把意图路由写明白，一样真调工具、一样留痕。配了模型就换成模型自己决定。界面上 `planner` 字段会如实写是 `rule` 还是 `llm`。

7 类意图：交期承诺、物料与净需求、计划订单、OA 流程与审批、系统连接状态、把握度拆解、插单代价（说「插单 / 急单 + 数量 + 交期」就真跑三方案）。

## 五、可观测性（这条最经得起查）

每次工具调用都记一条：

```json
{
  "tool": "sap_query_production_orders",
  "kind": "sap",
  "args": {"limit": 10},
  "ok": true,
  "mode": "real",
  "transport": "openjiuwen_toolcard",
  "ms": 9199.0,
  "actor": "ui",
  "at": "2026-12-21 09:02:50"
}
```

界面上「Agent 调度」页能看到：调度链路（第几步、调什么、为什么、多久、成功还是降级）+ 汇总答复 + 最近调用日志。

**任何一步降级都如实写出来**，不掩盖。比如 SAP 连不上，答复里会直接写「注意：sap_query_production_orders 失败（未配置 SAP ashost）」。

## 六、实测结果（2026-12-21）

| 问题 | 意图 | 调用的工具 | 结果 |
|---|---|---|---|
| 400000227273 这张单哪天能交 | 交期承诺 | 查生产订单 → 跑排程 | 三档 11/16、11/16、11/17，把握度 0.75 |
| 现在 SAP 和 OA 通不通 | 系统连接状态 | SAP 自检 → OA 自检 | 都连通，OA userid 2433 |
| 缺料情况怎么样 | 物料与净需求 | 查净需求 | MDRS 6 条真数据 |
| OA 流程 12345 审批到哪了 | OA 流程与审批 | 转 userid → 查流程 → 生成草稿 | 《38 集团-领料流程》当前节点「归档」，发起人 王丽华，4 个节点 333 个表单字段 |
| 为什么把握度只有这么点 | 把握度拆解 | 拆解把握度 | 0.75，逐项可解释 |

OA 那条是真流程数据，不是演示样例。

## 七、边界（不越线）

- SAP 侧**只读**：只查表、只跑本地算法，不写 SAP
- OA 侧**只生成草稿**：`oa_build_approval_draft` 只产出一张待审单，不提交。真提交要人在 OA 里确认，或由有权限的账号显式调用
- 连接器只连**测试机**（SAP sap-test.example.internal client 300 / OA oa-test.example.internal:8088），正式机需要在配置里显式声明
- 凭证只放本机 `config/sap.json` 和 `config/oa.json`，代码零密码

## 八、文件在哪

| 文件 | 作用 |
|---|---|
| `app/tool_registry.py` | 工具定义、openJiuwen 绑定、调用留痕、只读短缓存 |
| `app/agent_runtime.py` | 意图识别、编排（规则/LLM）、执行、汇总 |
| `connectors/oa_e9.py` | 泛微 E9 SOAP 连接器（命名空间无关解析） |
| `tests/test_agent.py` | 23 个用例，不依赖网络 |
| `scripts/smoke_tools.py` | 真连 SAP/OA 的冒烟测试 |
| `scripts/smoke_agent.py` | 5 个真实问题的编排测试 |
| `scripts/verify_dispatch_ui.py` | 浏览器验收「Agent 调度」页 |

## 九、踩过的坑（给后来人）

1. **`LocalFunction` 必须用项目自带的依赖目录**。site-packages 里那份 openjiuwen 缺 `pymilvus`，构造时会 `import openjiuwen.core.runner → context_engine → session → checkpointer → pymilvus` 直接炸。要用 `OJW_DEPS` 指的那份。
2. **OA 的 SOAP 字段名跟直觉不一样**：发起人是 `creatorName` 不是 `creater`；流程名是 `workflowName`；表单是 `fieldName` + `fieldShowName` + `fieldValue` 三个平行数组；流转日志是 `nodeName` + `operatorName` + `operateType`。写错就取到空。
3. **E9 的 XML 带默认命名空间**（`xmlns="http://webservices.workflow.weaver"`），正则必须允许可选前缀 `(?:[\w.-]+:)?`，否则 `<out>` 匹配不到 `<ns1:out>`。
4. **意图关键词会打架**：「SAP 和 OA 通不通」里有 `OA`，如果 OA 审批规则排在前面，会被抢走。系统状态规则要排第一。
5. **SAP 取数慢**（每次起 sapcli 子进程，6-16 秒），所以给只读工具加了 60 秒短缓存，Agent 连着调两次同一个工具时第二次直接命中缓存。

6. **导入 openjiuwen 要 20 秒上下，不能放启动路径上**。它要注册一堆 parser、加载 milvus 那套。原来在模块导入期就绑 ToolCard，`python app/server.py` 要等 **57 秒**才起。现在改成后台线程绑定（`warm_sdk_async()`）：服务 **1.7 秒**起，工具先走本地函数实现（结果完全一致），SDK 绑好后自动切到 `openjiuwen_toolcard` 通道。`/api/agent/capabilities` 的 `sdk_state` 如实报 `pending` / `ready` / `unavailable`，界面也照着显示，不假装已经绑好。

7. **两个模块实例会让 SDK 状态「消失」**。`server.py` 写 `import tool_registry`，`agent_runtime.py` 写 `from app import tool_registry` —— Python 会载入**两份不同的模块**，各有各的 `_SDK_TOOLS` / `_SDK_OK` / `_CALL_LOG`。症状很迷惑：后台线程明明绑好了 SDK、工具调用也确实走 `openjiuwen_toolcard`，但 `/api/agent/capabilities` 一直报 `pending`、`bound=0`。修法：全项目统一用顶层名 `import tool_registry`，只在被当成 `app.xxx` 导入时才退回 `from app import ...`。`tests/test_agent.py` 里加了 `TestModuleIdentity`，比的是**对象身份**（`assertIs`）而不是内容——两份实例内容长得一样，比长度发现不了。
