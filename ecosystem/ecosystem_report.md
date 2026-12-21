# openJiuwen 生态使用与贡献说明（2026-12-21 复核）

口径：只写本机实测过、能指出证据位置的东西。没起服务的、没跑通的、只跑了契约校验的，
分别标注，不合并成一句「已支持」。

## 1. 资产清单

7 类生态资产（Skill / SwarmSkill / 插件 / 连接器 / 专家 / 专家团 / issue-PR）的完整索引、各形态为什么不一样、怎么自查，见 [ASSETS.md](ASSETS.md)。本表只列实测结论。

| 资产 | 位置 | 依据的官方规范 | 校验结果 |
|---|---|---|---|
| Skill：纸箱排程 | `agents/skills/paper-box-scheduling/` | Skills 标准（`SKILL.md` frontmatter：name / description） | `scripts/run_demo.py --selftest` 通过；`SKILL.md` name 与目录名一致 |
| 专家团：8 个 Agent | `agents/delivery-chain/` | `agent_group` 包规范（manifest.name == 目录名、`agents/<id>/manifest.json` 为 `agent_template`、只有 leader 有 `AGENT.md`、根 `skills/` 自动合并给全员） | 官方加载器 `load_agent_group_package` 加载成功，8 个成员（见 §5 输出） |
| SwarmSkill：排程团队 | `agents/swarmskills/paper-box-scheduling-team/` | Swarm Skill 五文件结构（`SKILL.md` / `workflow.md` / `bind.md` / `dependencies.yaml` / `roles/*.md`） | 官方校验脚本：**0 error，0 warning**（见 §5） |
| 专家团共享技能副本 | `agents/delivery-chain/skills/paper-box-scheduling/` | 同上 Skills 标准 | 与 `agents/skills/` 同源复制，供专家团包内自动加载 |
| SAP ADT 只读连接器 | `connectors/sap_adt.py`（资产包 `ecosystem/connectors/sap-readonly/`） | 无（自研，走 SAP ADT REST） | 对 SAP 300 测试机只读拉取：生产订单 10 / 计划订单 10 / 净需求 6（2026-12-20） |
| **OA 只读连接器** | `connectors/oa_e9.py`（资产包 `ecosystem/connectors/oa-e9-readonly/`） | 无（自研，走泛微 E9 WorkflowService SOAP） | 对 OA 测试机 oa-test.example.internal:8088 真连：`getUserId` 返回 2433、`getWorkflowRequest` 拿到真实流程（4 节点 / 333 表单字段）；19 个单测覆盖解析 |
| **Agent 工具层** | `app/tool_registry.py` + `app/agent_runtime.py` | openJiuwen `ToolCard` / `LocalFunction` | 14 个工具全部绑定成功，调用 `transport=openjiuwen_toolcard`；Agent 按意图编排并逐步留痕 |
| Issue 草案 4 份 | `ecosystem/issues/` 下 4 份正文 | 上游 issue 模板 | **未提交**，索引见 [issue_drafts.md](issue_drafts.md) |
| **PR 补丁（已就绪）** | `ecosystem/pr/0001-agent-group-skip-diagnostics.patch` | 上游仓库 | **未提交**。+55/−5 行，`git apply --check` 通过、真打上内容一致、行为不变；说明见 `ecosystem/pr/PR_DESCRIPTION.md` |
| 专家：排产 `scheduler` | `ecosystem/experts/scheduler/` | `agent_template` 角色 + 依赖声明 | EXPERT.md 写清依赖、输入输出契约与边界；算法侧粗排细排可跑；专家团校验含本角色通过 |
| 专家：异常 `exception` | `ecosystem/experts/exception/` | 同上 | 契约完成；**三选项的代价自动计算待实现**，现在给的是区间不是精确值 |
| 插件：交付链 MCP | `ecosystem/plugins/deliverychain-mcp/`（实现 `integrations/mcp_server.py`） | MCP stdio，JSON-RPC 2.0 | initialize / tools/list / tools/call 实测通过；3 工具，底层 14 个工具按需取；转发到运行中的工作台 |

`agents/manifest.json`（8 元素数组）保留原位：`app/server.py:118` 的 `/api/agents` 和
`tests/test_platform.py:11`（断言长度 8）都在读它，删掉会打破现有测试。
它的定位是「业务角色职责清单」，与专家团的 `manifest.json`（单个对象 + `package_type`）是两种东西，
`agents/README.md` 里写明了区别。

## 2. 六个组件的接入实况：4 真实 SDK + 2 降级

判定逻辑在 [ojw_bridge.py:40-54](../app/ojw_bridge.py#L40-L54)：能 `import` 到官方包就记 `real_sdk`，
否则 `local_fallback`，前端和 REST 都按这个字段显示，不做二次美化。

**先看取舍，再看数字。** 6 个组件里我们真正依赖的只有两个：

| 押注 | 组件 | 为什么 |
|---|---|---|
| ✅ | `agent-core` | 工具层。12 个能力定义成 ToolCard，Agent 才能真正动手 |
| ✅ | `agent-protocol` | 协议层。MCP 出口，让任何运行时能调我们 |

其余四个是配套，不是主攻：

| 组件 | 我们怎么用 | 不当成什么 |
|---|---|---|
| `agent-memory` | 记偏差、形成 RSI 候选 | 不当成核心卖点 |
| `jiuwenswarm` | **当入口用**——业务员在对话框/飞书问一句 | 不当成开发框架 |
| `agent-gateway` | 缺重服务，按官方允许方式降级 | 不硬撑 |
| `SkillHub` | 本地按规范打包 | 不假装已发布 |

这个取舍是有意的：**官方自营的横向能力（安全护栏、AgentOps 观测、算法进化、模型路由）
我们一个都不碰。** 碰了就是「我也做了个更差的」。我们只在工具层和协议层下注，
力气全放在排程算法这个官方生态里的空白上。

下面 2.1–2.6 是各组的实测证据，按实际结果标注，不合并成一句「已支持」。

### 2.1 agent-core（real_sdk）— 工具定义与执行

业务链路里干什么：把「查交期窗口 / 提交人工决策 / 查机台负荷」三个动作定义成 MCP 工具，
用官方 `ToolCard` + `LocalFunction` 承载，`invoke()` 真实执行。

证据：[ojw_bridge.py:196-214](../app/ojw_bridge.py#L196-L214)（三个工具卡的构造）、
[ojw_bridge.py:232-252](../app/ojw_bridge.py#L232-L252)（`call_tool()` 优先走 SDK，异常才落到本地实现，
并把实际用的模式写进调用日志）。

### 2.2 agent-memory（real_sdk）— 偏差信号的混合检索

业务链路里干什么：RSI 把「把握度为什么从 0.75 掉到 0.67」这类偏差写成记忆，
下次识别偏差时用关键词 + 向量混合检索捞相似历史，避免同一个坑踩两次。

证据：[ojw_bridge.py:263-288](../app/ojw_bridge.py#L263-L288)（`assemble()` 初始化、Scope 与
`AuthContext`/`Surface.INTERNAL` 安全上下文）、[ojw_bridge.py:291-320](../app/ojw_bridge.py#L291-L320)
（`add` / `search`，`top_k` 与 `with_trajectory` 都走真实参数）。
初始化失败时错误串会写进 `_MEM_ERROR`，并在 `status()` 里显示，不会静默降级成「一切正常」。

### 2.3 jiuwenswarm（real_sdk，但有已知缺陷）— 团队契约

业务链路里干什么：把 7 专家 + 1 总管的协作定义当契约校验，并输出编排 DAG
（接单 → 商务 → 价格 → 物料 → 排程 → 答复 → 异常 → 总管）。

证据：[ojw_bridge.py:342-372](../app/ojw_bridge.py#L342-L372)。

**这里必须说清一件事**：`team_contract()` 用 glob 找的是
`jiuwenswarm/resources/agent/workspace/plugins/agent_groups/*/agents/*/manifest.json`，
也就是 **SDK 自带的样例 manifest**，不是本项目的 `agents/delivery-chain/`。
所以它返回的 `valid=True` 只证明「SDK 装好了、样例契约读得到」，**不证明本项目团队包合规**。
本项目团队包的合规性是另一条独立证据：用官方 `agent-group-creator` 的校验脚本加载
`agents/delivery-chain/`，得到 8 个成员（§5）。这个假阳性是本轮发现的最值得上游修的点之一，
已记进 [issue 草案 1](issue_drafts.md)。

### 2.4 agent-protocol（real_sdk）— MCP 2025-06-18

业务链路里干什么：对外暴露标准 MCP 端点（`initialize` / `tools/list` / `tools/call`），
让 ERP、CRM 或别的 Agent 直接调交付链的三个工具，不用为每家系统写一套私有接口。

证据：[ojw_bridge.py:250-251](../app/ojw_bridge.py#L250-L251)（协议层承载同一次工具调用）、
[ojw_bridge.py:97-108](../app/ojw_bridge.py#L97-L108)（协议版本、端点、传输方式、暴露工具）。
实测命令与 curl 示例见 `docs/外部系统对接指南.md`。

### 2.5 agent-gateway（local_fallback）— Web Channel

业务链路里干什么：把 Agent 之间的协同消息封成 E2A 渠道消息（`msg_id` / `sender` / `ts` / `payload`），
供 Web、企微等渠道接入。

为什么是降级：官方这一项要起 AgentServer（重服务）。本机没起，只做消息契约。
证据：[ojw_bridge.py:397-411](../app/ojw_bridge.py#L397-L411)，`transport` 字段如实写
`web_channel_contract`，不是 `real_sdk`。
升级条件：另起 AgentServer 后改 `HAS_GATEWAY` 判定即可切换。

### 2.6 skillhub（local_fallback）— 技能包规范

业务链路里干什么：校验 `paper-box-scheduling` 技能包的 `SKILL.md` frontmatter
（`name` / `description` 是否齐全），确保技能能被 SkillHub 收进去。

为什么是降级：官方这一项要 MySQL + MinIO（重服务）。本机只做规范校验。
证据：[ojw_bridge.py:375-394](../app/ojw_bridge.py#L375-L394)（正则解析 frontmatter，写 `valid`）、
[ojw_bridge.py:414](../app/ojw_bridge.py#L414)（被校验的路径指向 `agents/skills/paper-box-scheduling/SKILL.md`）。

> 这也是为什么 `agents/skills/paper-box-scheduling/` 必须留在原位：
> 这条路径是硬编码的，挪走会让这一项直接失效。

## 3. 已知缺陷（写在明面上，不藏）

1. **`team_contract()` 校验错对象**（§2.3）：`valid=True` 是 SDK 样例的结论，不是本项目团队包的。
2. **调用日志不足以做归因**：`_CALL_LOG` 是内存 `deque(maxlen=400)`，`args`/`result` 各截 240 字符，
   不记 token 数、不记预算消耗；`call_tool()` 里 `except Exception` 把 SDK 异常吞掉后直接降级，
   日志里**分不清「real_sdk 调失败」和「压根没装 SDK」**。想按预算归因的上游 issue（#16390 方向）
   正好卡在这里，见 [issue 草案 2](issue_drafts.md)。
3. **agent_group 被静默跳过**：旧包放在 `agents/` 下、目录名不等于 `manifest.name`，官方扫描器返回 `[]`，
   一句报错都没有。现在包已挪到 `agents/delivery-chain/`，但这属于「只能靠踩坑才知道」的规则，
   见 [issue 草案 1](issue_drafts.md)。

## 4. 复现方式

环境：Windows 10 / Python 3.13.2 / openjiuwen 0.1.21 / workswarm 0.2.9 / jiuwenmemory 0.2.1 /
MCP 2025-06-18。SDK 在项目外 `E:\Desktop\Ai\_openjiuwen_deps\`（通过 `OJW_DEPS` 指定），不计入作品代码量。

```powershell
# 1) 专家团包：官方加载器校验
python "C:\Users\<你>\AppData\Local\Programs\Python\Python313\Lib\site-packages\jiuwenswarm\resources\agent\workspace\skills\agent-group-creator\scripts\register_group.py" --validate-only "<项目>\agents\delivery-chain"

# 2) SwarmSkill 五文件：官方校验脚本
python "C:\Users\<你>\AppData\Local\Programs\Python\Python313\Lib\site-packages\jiuwenswarm\resources\agent\workspace\skills\swarmskill-creator\scripts\validate_swarmskill.py" "<项目>\agents\swarmskills\paper-box-scheduling-team"

# 3) 排程技能自检
python "<项目>\agents\skills\paper-box-scheduling\scripts\run_demo.py" --selftest
```

本机实测输出（2026-12-21）：

```
# 专家团包
PRE-CHECK: README / symlink / [TODO / SKILL.md frontmatter -> OK
RESULT: PASS (8 agents)
  - leader
  - intake
  - business
  - pricing
  - material
  - scheduler
  - reply
  - exception

# SwarmSkill
[PASS] 0 warning(s), 0 error(s).
```

> 说明：本机 `site-packages` 是残缺 pip 安装（缺 `portalocker`、`pymilvus`、
> `opentelemetry-semantic-conventions`），`register_group.py` 的 `main()` 在导入注册模块时就断了，
> 与本项目包无关。上面第一段输出是这样得到的：直接调用该脚本自带的 `validate_package_content()`
> （README / 符号链接 / `[TODO` / `SKILL.md` frontmatter 四道检查），再调脚本 `main()` 用的同一个
> `load_agent_group_package()`；为绕过遥测栈，只预注册了 `openjiuwen.agent_teams` 的父级包，
> 加载器本身是官方原版。依赖完整的机器上直接跑原命令即可，结果应一致。
> 第二段（SwarmSkill）是原命令直接跑出来的，没有绕任何东西。

## 5. 复用价值

| 对生态 | 具体是什么 |
|---|---|
| 一份能跑的制造业 agent_group 参考实现 | 8 个成员的目录结构、persona、交接信封（`status` / `evidence` / `uncertainty`）、只有 leader 有 `AGENT.md` 的约定，都可以照抄 |
| 一个五文件齐全的 SwarmSkill 样板 | 顺序流水线 + HOTS 人工闸门的写法；`bind.md` 里把并发、时长、token 三个预算写成具体数字 |
| 一个非 IT 场景的实测记录 | 纸箱交期承诺：接单 → 商务 → 报价 → 物料 → 排程 → 答复 → 异常，每步都有可核对的输出 |
| 两条能改产品的观察 | agent_group 静默跳过（诊断体验）、调用日志无法归因预算（可观测性） |

## 6. 许可证与官方资源

本包不捆绑 openJiuwen 源码；安装与使用遵循对应官方仓库与发行包的许可证、版本与依赖要求。

- https://github.com/openJiuwen-ai/jiuwenswarm
- https://github.com/openJiuwen-ai

当前**没有**向上游提交 Issue 或 PR，也没有把资产发布到 Agentic Hub；草案见
[issue_drafts.md](issue_drafts.md)，公开前需先过许可证、文档与安全审查。
