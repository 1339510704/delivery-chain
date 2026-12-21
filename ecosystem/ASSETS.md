# 生态资产清单

官方列了 7 类生态资产：Skill / SwarmSkill / 插件 / 连接器 / 专家 / 专家团 / issue-PR。
这里按类列清我们发布了什么、在哪、是什么形态、验到什么程度。

## 一眼看全

| 类型 | 资产 | 在哪 | 形态 | 验证状态 |
|---|---|---|---|---|
| Skill | `paper-box-scheduling` | `agents/skills/paper-box-scheduling/` | SKILL.md + 可独立跑的算法脚本 + 示例数据 + `mcp/tools.json` | `scripts/run_demo.py` 可独立运行 |
| SwarmSkill | `paper-box-scheduling-team` | `agents/swarmskills/paper-box-scheduling-team/` | SKILL.md + workflow + bind + 8 个角色契约 + 依赖声明 | 契约完整，依赖写明 |
| 专家团 | `delivery-chain` | `agents/delivery-chain/` | group manifest + 8 成员（各带 manifest 与 persona）+ leader 的 AGENT.md + 内嵌 Skill | `validate_agent_group.py` 65 项 **PASS** |
| 专家 | 排产专家 `scheduler` | `ecosystem/experts/scheduler/` | EXPERT.md + expert.json（依赖、输入输出契约、边界） | 算法可跑；专家团校验含本角色通过 |
| 专家 | 异常专家 `exception` | `ecosystem/experts/exception/` | EXPERT.md + expert.json | 契约完成；三选项的代价自动计算**待实现** |
| 连接器 | SAP 只读 `sap-readonly` | `ecosystem/connectors/sap-readonly/` | CONNECTOR.md + connector.json + 配置模板 | 测试机实测：三条路由全部 `ok=true, mode=real` |
| 连接器 | 泛微 E9 只读 `oa-e9-readonly` | `ecosystem/connectors/oa-e9-readonly/` | CONNECTOR.md + connector.json + 配置模板 | 测试机实测：连通、userid 2433、`mode=real` |
| 插件 | 交付链 MCP `deliverychain-mcp` | `ecosystem/plugins/deliverychain-mcp/` | PLUGIN.md + plugin.json + `config.example.yaml` | 3 工具实测通过，81/81 单测覆盖握手 |
| issue/PR | 4 份 issue + 1 个补丁 | `ecosystem/issues/`、`ecosystem/pr/` | 可直接提交的正文 + `git apply --check` 通过的 patch | **尚未提交到上游**，见下方说明 |

7 类全都有。issue/PR 那类只有素材，还没发出去——这一条如实标着，不写成已发布。

## 为什么同一个能力要做成不同形态

这不是为了凑数。**形态由"谁来用、怎么用"决定**：

| 谁 | 想要什么 | 该用什么形态 |
|---|---|---|
| 只想算交期的排产员 | 一个能算日期的函数/命令 | **Skill**——`python scripts/run_demo.py` 直接出结果 |
| 想让一整个团队按流程跑 | 一套能编排的协作流程 | **SwarmSkill**——workflow + 8 角色契约 |
| 想让 AI 助手按角色分工干活 | 可导入的智能体包 | **专家团**——manifest + persona，能导入就开跑 |
| 只要"算交期"这一个角色 | 单个专家 | **专家**——不用装 8 个人 |
| 想接自己的 SAP / OA | 稳定的连接件 | **连接器**——只管取数，不管业务 |
| 已经在用别的 Agent 框架 | 不改框架就能接 | **插件**（MCP）——配一行配置 |

同一份排程算法，在这六种形态里都指向同一套 `engine/`。
不存在"另一套实现"——这就是为什么插件选择转发而不是重写。

## 各类型的细节

### Skill：paper-box-scheduling

算法本体，能被任何 Agent 框架调。含：

- `SKILL.md`：什么时候用、怎么调、返回什么
- `scripts/deliverychain/`：`rough.py`（粗排）、`fine.py`（细排）、`promise.py`（三档交期）、`model.py`、`render.py`
- `scripts/data/`：示例订单、资源、工艺路线
- `scripts/mcp/tools.json`：工具声明

**两份副本说明**：`agents/skills/` 一份用于独立发布，`agents/delivery-chain/skills/` 一份是专家团内嵌（保证专家团自包含、可单独导入）。两份内容一致，改的时候要同时改。

### SwarmSkill：paper-box-scheduling-team

团队级技能包：`SKILL.md` 讲怎么编排，`workflow.md` 讲五步链，`bind.md` 讲怎么绑，
`roles/` 下 8 个角色各有职责、验收标准、边界、输出 schema、内联 persona。
`dependencies.yaml` 声明依赖。

### 专家团：delivery-chain

1 个 Leader + 7 个专家。每个成员有 `manifest.json` 和 `persona/<角色>.md`，
Leader 额外有 `AGENT.md`（团队怎么被带起来，与 persona 分工不同）。

`scripts/validate_agent_group.py agents/delivery-chain` → **PASS，65 项通过**。

### 专家：scheduler / exception

从专家团里拆出来单独发布的两个角色，因为它们是**能单独用**的：

- `scheduler` 单独就是一台算交期的机器
- `exception` 单独就是一个"计划被打断时给你三个选项"的助手

它们不复制 persona，而是指向专家团里的角色目录，避免两处不一致。
`expert.json` 里写清依赖（Skill、连接器、其他专家）和输入输出契约。

### 连接器：sap-readonly / oa-e9-readonly

只负责取数，不做业务判断。实现在 `connectors/`，资产包只放说明、清单和配置模板。

- SAP：`connectors/sap_adt.py`（sapcli 通道，推荐）、`connectors/sap_rfc.py`（PyRFC 通道）
- OA：`connectors/oa_e9.py`（WorkflowService SOAP）

两者都只读。写操作走另一条路（`business_closure.py` 的写回 + 审批 + 审计 + 回滚）。

### 插件：deliverychain-mcp

MCP stdio 服务，把交付链挂到 JiuwenSwarm 这类客户端上。

只暴露 3 个工具（`ask` / `call_tool` / `list_tools`），底层 12 个工具按需取，
上下文不随工具数增长。所有调用转发到运行中的工作台，保证客户端与界面拿到同一套结果。

### issue/PR

4 份 issue 正文（`ecosystem/issues/`）+ 1 个上游补丁（`ecosystem/pr/0001-agent-group-skip-diagnostics.patch`，
`git apply --check` 通过）。

**状态：素材就绪，尚未提交到上游。** 上游在 GitCode 而非 GitHub，提交需要签 CLA，
这一步等账号就位再做。不写成已发布。

## 自查

```bash
# 专家团结构
python scripts/validate_agent_group.py agents/delivery-chain

# Skill 能不能独立跑
python agents/skills/paper-box-scheduling/scripts/run_demo.py --selftest

# MCP 插件能不能握手
python -m unittest tests.test_platform -v
```
