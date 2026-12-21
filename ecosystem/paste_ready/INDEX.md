# 可直接粘贴的 issue 文本

> 每份文件里就是「标题 + 正文」，整份复制进 GitHub 的 issue 提交框即可。
> 顶部的 `# 标题` 那一行粘到「Title」框，其余粘到正文框。

| 顺序 | 文件 | 标题 | 建议标签 |
|---|---|---|---|
| 1 | `1_bug_agent_group_name.md` | [Bug/DX]: agent_group 包的 `name` 与目录名不一致时被静默跳过，无日志无提示，专家团列表直接为空 | bug, dev-experience |
| 2 | `2_feedback_manufacturing.md` | [Experience Feedback]: 制造业排程专家团接入实测：8 专家 agent_group + 确定性算法工具，跑通后沉淀 4 条接入建议 | experience-feedback |
| 3 | `3_feature_skillhub_cli.md` | [Feature Request] Provide an offline CLI for SkillHub SKILL.md spec validation | enhancement, skillhub |
| 4 | `4_docs_memory_immediate.md` | [Question / Feature] Guidance for immediate recall after agent-memory add(), and search result structure | question, docs, agent-memory |

## 提交顺序为什么是这样

1 号（专家团 name 静默跳过）是**真 bug**，附了可直接 `git apply` 的补丁，先提它；
2 号是制造业场景的实测反馈，正文里会引用 1 号，所以放第二个；
3、4 号是独立的 feature / question，先后无所谓。

## 提交前还要做三件事

- [ ] 到仓库搜一遍有没有重复 issue（关键词：agent_group name / 静默跳过 / SkillHub CLI / memory add 即时检索）
- [ ] 1 号提完后，把编号回填到 2 号的「关联 issue」处
- [ ] PR 补丁等 1 号被维护方认可后再提，避免 issue/PR 同时开造成重复
