# PR 说明：agent_group 扫描跳过时不再静默，给出可诊断的原因

> 状态：**已准备好，未提交**。对外提交属公开动作，需团队确认后发起。
> 目标仓库：openJiuwen / jiuwenswarm
> 基于版本：workswarm 0.2.9（本机 `workswarm-0.2.9.dist-info`）
> 改动文件：`jiuwenswarm/agents/harness/team/expert_org/agent_group_scan.py`（+55 / −5）

---

## 一、问题

`scan_agent_group_dirs()` 有 6 处 `continue`，全部**静默跳过**——没有日志、没有异常、没有返回值提示。

最伤人的是这一处：

```python
if manifest.get("name") != safe_name:
    continue
```

加载器按**目录名**给包建键，所以 `manifest.json` 里的 `name` 必须逐字符等于所在目录名。新人接入时，「把中文展示名写进 `name`」是极自然的直觉：

```json
// 目录叫 delivery-chain，name 却写了中文展示名
{
  "name": "交付链专家团",
  "package_type": "agent_group",
  "display_name": {"zh": "交付链专家团", "en": "Delivery Chain Team"}
}
```

结果：**专家团列表里什么都没有**。没有报错、没有警告、日志里也没有痕迹。

更让人迷惑的是 `_reject_name()`（同文件 L12-20）只拒绝空名、`.`、`..`、路径分隔符和绝对路径，**并不限制中文、大小写、下划线**——从校验角度这个中文目录名是「合法」的，于是「看起来没问题、实际被跳过」的困惑被放大了。

## 二、复现

```python
from pathlib import Path
from jiuwenswarm.agents.harness.team.expert_org.agent_group_scan import scan_agent_group_dirs

# 目录名 demo-team，manifest.name 写 "演示团队"
root = Path("./roots/local")
print(scan_agent_group_dirs([("local", root)]))   # → []，没有任何提示
```

把 `manifest.name` 改成 `demo-team`，同一个目录立刻能被扫到。也就是说唯一的差别就是名字，但用户得不到任何线索。

## 三、改动

给跳过加两条可见通道，同时不改变扫描结果。

**1. 可选回调 `on_skip(name, path, reason)`**

调用方可以自己收集被跳过的包，做诊断页或自检工具，不必解析日志。

**2. 分级日志**

| 跳过原因 | 级别 | 理由 |
|---|---|---|
| manifest 声明 `agent_group` 但 `name` 与目录名不符 | **WARNING** | 用户错误，必须让他看见 |
| 同一个 name 被多个来源声明 | **WARNING** | 用户错误，且会导致「以为加载了其实没有」 |
| 没有可读的 manifest.json | DEBUG | 扫描根下绝大多数目录都不是专家团包 |
| `package_type` 不是 `agent_group` | DEBUG | 同上 |
| 路径非法 / 越出扫描根 | DEBUG | 防御性分支 |

WARNING 的文案直接把该怎么修写出来：

```
agent_group skipped: .../roots/local/bad-dir-name
(manifest name '交付链专家团' does not match directory name 'bad-dir-name';
 the loader keys packages by directory name, so rename the directory or fix manifest.name)
```

多来源冲突的文案会列出是哪些来源：

```
agent_group skipped: ... (name 'demo-team' is claimed by 2 packages
 (sources: local, workspace); only one source may provide a given name)
```

## 四、为什么不直接抛异常

抛异常会改变现有行为：当前「跳过非法包、继续加载其他包」是有意的容错设计（docstring 明确写了），直接改成抛异常会让一个坏包搞挂整个扫描。所以选择「行为不变 + 原因可见」。

## 五、向后兼容

- `roots` 参数不变，返回类型不变，扫描结果不变
- `on_skip` 是**仅关键字**参数，默认 `None`，老调用方一行都不用改
- 回调抛异常不会影响扫描（内部捕获后打 DEBUG），避免诊断代码反过来搞挂主流程
- 没有配置 `logging` 时，WARNING 走 Python 默认的 lastResort handler（输出到 stderr），不会静默消失

## 六、验证

补丁生成脚本 `scripts/build_pr_patch.py` 做四件事，都跑通了：

1. **生成 unified diff**：+55 / −5 行
2. **编译**：`py_compile` 通过
3. **行为验证**（临时目录搭 4 种包，跑真实扫描）：

```
返回包：['good-team']                    ← 结果跟改之前一致
on_skip 记录：3 条                        ← 每个跳过都有回调
名字不符的回调：manifest name '交付链专家团' does not match directory name 'bad-dir-name'…
WARNING：1 条（名字不符被提到 WARNING）
普通目录：只 DEBUG，不刷屏
```

4. **`git apply` 验证**（临时 git 仓库里真打一次）：

```
git apply --check：通过
git apply：通过，打上后内容与改好版本一致
```

补丁文件是纯 LF（仓库本身也是 LF）。在 Windows 上 `core.autocrlf=true` 时 apply 会把内容写成 CRLF，那是 git 的换行策略，不是补丁问题。

## 七、这个改动能带来什么

专家团（agent_group）是 Agentic Hub 的核心资产类型之一。新人接入时踩这个坑的概率很高，而这个错误**比报错更难查**——报错至少告诉你哪里错了。

一条 WARNING 就能把首次接入的排查时间从「逐个字段试 + 读源码」降到「看日志」。

## 八、和 issue 的关系

对应 issue 草案：`docs/issue_草案1_agent_group静默跳过.md`

issue 里给的是三个选项（加日志 / 加诊断命令 / 改文档），这个 PR 落地的是第 1 项里最轻的那半——不改任何 API 语义，只让原因可见。如果维护方希望连文档一起改，可以再补一条文档 PR。

## 九、文件

| 文件 | 说明 |
|---|---|
| `0001-agent-group-skip-diagnostics.patch` | unified diff，`git apply` 直接用 |
| `_work/agent_group_scan.py` | 改好的完整文件（方便直接对照） |
| `PR_DESCRIPTION.md` | 本文件 |
