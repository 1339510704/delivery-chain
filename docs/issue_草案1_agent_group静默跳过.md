# Issue 草案 1：agent_group 包的 name 与目录名不一致时被静默跳过

> 状态：**草案，未提交**。提交前需用户确认。
> 建议标签：`[Bug]` / `status/TODO`（开发者体验类）
> 提交位置：https://github.com/openJiuwen-ai/jiuwenswarm/issues（GitHub ↔ GitCode 双向同步）

---

## 标题

**[Bug/DX]: agent_group 包的 `name` 与目录名不一致时被静默跳过，无日志无提示，专家团列表直接为空**

---

## 现象

按官方结构准备一个专家团包，目录名 `delivery-chain`，`manifest.json` 里 `name` 写的是中文展示名「交付链专家团」：

```json
{
  "name": "交付链专家团",
  "package_type": "agent_group",
  "display_name": {"zh": "交付链专家团", "en": "Delivery Chain Team"},
  "instruction": "...",
  "agents": ["leader", "intake", "business", "pricing", "material", "scheduler", "reply", "exception"],
  "skills": ["paper-box-scheduling"]
}
```

结果：**专家团列表里什么都没有**。没有错误提示、没有警告、日志里也没有任何痕迹。

排查时只能逐个字段试，最后去读源码才发现：加载器要求 `name` 必须**逐字符等于目录名**，中文名对不上英文目录名，于是整包被跳过。

## 源码位置

`jiuwenswarm/agents/harness/team/expert_org/agent_group_scan.py`

```python
# L64-66  manifest 读不到 / JSON 解析失败 → 静默 continue
manifest = _read_manifest(candidate)
if manifest is None:
    continue

# L67-68  package_type 不对 → 静默 continue
if manifest.get("package_type") != "agent_group":
    continue

# L69-70  name 与目录名不一致 → 静默 continue   ← 本次反馈的点
if manifest.get("name") != safe_name:
    continue

# L74-76  多来源同名冲突 → 静默 continue
if len(matches) != 1:
    continue
```

`scan_agent_group_dirs` 的 docstring 也明确写了：

> Multi-source name conflicts are skipped. Invalid / non-agent_group manifests are skipped.

也就是说这是**有意的设计**（跳过而非报错），但问题是：**跳过时没有任何可观测的输出**。

另外注意 `_reject_name`（L11-20）只拒绝空名、`.`、`..`、含路径分隔符、绝对路径，**并不限制中文、大小写、下划线**——所以从校验角度中文目录名是"合法"的，进一步加深了"看起来没问题、实际被跳过"的困惑。

## 复现步骤

1. 在任意 agent_group 根目录下建 `delivery-chain/manifest.json`
2. `manifest.json` 里 `package_type` 写 `agent_group`，`name` 写任意不等于目录名的值（中文最容易踩，因为中文是更自然的展示名）
3. 让加载器扫描该目录
4. 观察：专家团列表为空，且无任何提示

对照实验：把 `name` 改成 `delivery-chain`（与目录名一致），立即能加载。

## 期望行为

任一即可：

1. **最小改动**：静默 `continue` 前打一条 `WARNING` 日志，带上目录路径和跳过原因（`name mismatch: manifest="交付链专家团" dir="delivery-chain"`）。用户查日志就能定位。
2. **更好**：提供一个诊断入口（如 `jiuwenswarm doctor agent-group --root <path>` 或 `--list-skipped`），输出「扫描到 N 个目录，成功加载 M 个，跳过 K 个及原因」。
3. **文档**：在专家团上架指南里用粗体写明「`name` 必须与包目录名完全一致」，并给一个反例。

我们倾向第 1 + 3 项，成本低、收益直接。

## 我们做的临时方案

写了一个自检脚本，遍历 `agents/` 下所有子目录，校验每个 `manifest.json` 的 `name` 是否等于所在目录名，不等的直接报出来。这能在提交前拦住问题，但属于用户侧自建，每个新接入的人都要重新踩一遍。

## 环境

- OS：Windows 11 x86-64
- Python：3.13.2
- workswarm：0.2.9（`import jiuwenswarm`）
- openjiuwen：0.1.21

## 为什么值得改

专家团（agent_group）是 Agentic Hub 的核心资产类型之一。新人接入时，「manifest 写了中文展示名」是极自然的直觉，而这个错误**没有任何反馈**——比报错更难查，因为报错至少告诉你哪里错了。

一条 WARNING 日志就能把首次接入的成功率显著拉高。

---

## 提交前检查

- [ ] 确认 workswarm 版本仍是 0.2.9（若用户环境已升级，重新验证行号）
- [ ] 在 GitHub 搜一下有没有重复 issue（关键词：agent_group name mismatch / 静默跳过）
- [ ] 决定是否同时提 PR（加一行 logger.warning）
- [ ] 用户确认后再提交
