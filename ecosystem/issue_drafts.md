# Issue / 反馈草案索引

两份草案都是**未提交**状态，正文在 `docs/` 下，这里只做索引。提交前必须取得用户明确授权。

| # | 草案 | 类型 | 指向的问题 | 状态 |
|---|---|---|---|---|
| 1 | [agent_group 包的 name 与目录名不一致时被静默跳过](../docs/issue_草案1_agent_group静默跳过.md) | Bug / 开发者体验 | 包目录名 ≠ `manifest.name` 时，官方扫描器返回 `[]`，无任何报错；成员 manifest 的 `name` 写中文会让 `agent_card.id` 变中文、`display_name` 变空 | 未提交 |
| 2 | [制造业排程场景接入实测（8 专家 agent_group）](../docs/issue_草案2_制造业场景接入实测.md) | Experience Feedback | 从零接入一个制造业多 Agent 团队的真实过程：哪些规则只能靠踩坑发现、调用日志为什么无法按预算归因 | 未提交 |

## 证据出处

- 草案 1 的复现路径与报错原文：本仓库 `agents/README.md`「校验」一节；
  对应代码位置 `app/ojw_bridge.py:342-372`（`team_contract()` 读的是 SDK 样例 manifest）。
- 草案 2 的实测数据：`app/ojw_bridge.py:232-252`（调用日志只有 `deque(maxlen=400)`，
  `args`/`result` 截 240 字符，无 token 与预算字段）、`connectors/sap_adt.py`（SAP 300 只读拉数）。

## 提交前要做的事

1. 用户确认提交（本仓库规则：对外发布 issue/PR 前必须取得明确授权）。
2. 去掉本机绝对路径与内网信息。
3. 核对上游是否已有同题 issue，避免重复。
4. 附最小复现：一个目录名与 `manifest.name` 不一致的包，加上扫描器返回 `[]` 的截图或日志。
