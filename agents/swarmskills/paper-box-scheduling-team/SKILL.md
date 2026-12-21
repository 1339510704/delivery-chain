---
name: paper-box-scheduling-team
description: |
  7+1 角色顺序流水线：把一张询单拆成商务、报价、物料、排程四道结论，再合成一张带三档日期与把握度的交期答复单；异常时升级人工决策后局部重排。
  Use when 用户问"这张单能不能接、哪天能交、有多大把握"，或要插单、改期、查机台负荷、评估缺料与停机影响。
  Do NOT use for 单纯调排产算法参数、单纯算报价、采购执行与车间报工，也不要用于没有交期承诺诉求的通用排程研究。
version: "0.1"
kind: swarm-skill
roles:
  - id: leader
    kind: ai_agent
    purpose: 明确目标、拆四问、分派与复核，把无法裁决的分歧原样交用户
    skills: []
    tools: []
  - id: intake
    kind: ai_agent
    purpose: 把原始询单变成结构化订单，缺字段列清单退回，不猜不填默认值
    skills: []
    tools: []
  - id: business
    kind: ai_agent
    purpose: 判断商务能否接单，超 MOQ 或信用冻结并写审批建议与可选方案
    skills: []
    tools: []
  - id: pricing
    kind: ai_agent
    purpose: 核算原纸、工时、损耗、运费与毛利，给可接价格或不可接原因
    skills: []
    tools: []
  - id: material
    kind: ai_agent
    purpose: 算原纸净需求与库存、在途、替代料，给齐套结论或替代到货日
    skills: []
    tools: []
  - id: scheduler
    kind: ai_agent
    purpose: 用排程技能做粗排找窗口与瓶颈机台细排，给机台时间段与影响清单
    skills: [paper-box-scheduling]
    tools: [python]
  - id: reply
    kind: ai_agent
    purpose: 把排程结果写成交期答复单，附三档日期、把握度、前提与重排触发条件
    skills: [paper-box-scheduling]
    tools: []
  - id: exception
    kind: ai_agent
    purpose: 插单撤单缺料停机时算受影响订单，给加价、降级、拒单三个选项与代价
    skills: [paper-box-scheduling]
    tools: []
---

# 纸箱交期承诺团队（paper-box-scheduling-team）

这是一条顺序流水线：接单先结构化，商务与物料并行把关，报价跟在商务之后，齐套后进排程，
最后由答复角色收口成一张可签字的单。它解决的是单一 Agent 最容易翻车的那个问题——
**谁都能报一个日期，但没人能说清这个日期是怎么算出来的、前提破了怎么办**。

## Workflow

0. **Pre-flight: 检查依赖** — 读 [dependencies.yaml](dependencies.yaml)。
   `required: true` 缺了就大概率跑不通，`required: false` 缺了降级但仍可用。是否继续**由用户决定**。
   所有技能都缺时仍可运行：角色靠 persona 内联提示工作，但排程只能给粗估、给不出机台级结果。

1. **接单** — `intake` 把原始询单（自然语言、表格行、单据）转成结构化订单。
   必填字段缺失或数字自相矛盾时回 `status: need_input` 并列出缺什么，交 leader 问用户。
   输入输出字段见 [roles/intake.md](roles/intake.md)。

2. **商务与物料并行** — `business` 查 MOQ、最低米数、拼单、信用账期；
   `material` 展开 BOM、算 MRP 净需求、查库存与在途、做 ATP。
   两者互不依赖，leader 同时下发，收齐再往下走。任一方 `blocked` 就停在 leader 这里。

3. **报价** — `pricing` 只在商务通过后跑。它算原纸、工时、损耗、运费，检查毛利底线。
   商务冻结的单不报价，直接回 leader 写冻结原因与审批建议。

4. **排程** — `scheduler` 只在物料齐套且商务未冻结时跑。
   先 RCCP 粗排找最早可行周（负荷率 ≤ 85%），再排五类瓶颈机台的分钟级工序，
   每天留 8% 插单槽。排不进就说排不进并给最早可行日。算法与参数见
   [../delivery-chain/skills/paper-box-scheduling/SKILL.md](../delivery-chain/skills/paper-box-scheduling/SKILL.md)。

5. **答复** — `reply` 把排程结果写成交期答复单：三档日期、把握度、前提条件、重排触发条件、版本号。
   把握度低于 60% 标"建议人工确认"，风险项超过 3 个标"高风险，建议升级"。

6. **异常分支（可随时插入）** — `exception` 监听插单、撤单、缺料、停机。
   事件一到就冻结当前答复单，算受影响订单与推迟天数，给出三个选项与代价，交 leader。

7. **HOTS 人工决策** — leader 把三个选项连同代价原样交给用户，**不替用户拍板**。
   用户选定后回到第 4 步做局部重排（冻结区前 2 天不动），出 V2 答复单，V1 保留供追溯。

8. **Final: 出交期答复单** — 含三档日期、把握度、前提条件、重排触发条件、版本号、影响清单（重排时）。
   缺任一项不算交付。格式见 [workflow.md](workflow.md) § Final Report Format。

## Roles

| id | Purpose | When dispatched | Input | Key dependencies | Role file |
|---|---|---|---|---|---|
| leader | 拆四问、分派、复核、汇总，冲突原样上交 | 每次运行，全程 | 用户原话 | 无 | [roles/leader.md](roles/leader.md) |
| intake | 结构化订单，缺字段退回 | 第一步，必跑 | 原始询单 | 无 | [roles/intake.md](roles/intake.md) |
| business | 商务门槛与审批建议 | 与 material 并行 | 结构化订单 | 无 | [roles/business.md](roles/business.md) |
| pricing | 成本与毛利底线 | business 通过后 | 订单 + 商务结论 | 无 | [roles/pricing.md](roles/pricing.md) |
| material | 齐套结论与替代到货日 | 与 business 并行 | 结构化订单 | 无 | [roles/material.md](roles/material.md) |
| scheduler | 粗排窗口 + 瓶颈机台细排 | 齐套且未冻结 | 订单 + 齐套日 + 负荷 | paper-box-scheduling, python | [roles/scheduler.md](roles/scheduler.md) |
| reply | 三档交期与把握度 | 排程完成后 | 排程结果 + 物料信息 | paper-box-scheduling | [roles/reply.md](roles/reply.md) |
| exception | 异常影响与三选项 | 事件触发，随时插入 | 事件 + 排程快照 | paper-box-scheduling | [roles/exception.md](roles/exception.md) |

> 派发每个 teammate 之前，先读它的 role 文件，把 `## Inline Persona for Teammate` 整段贴进派发提示。
> 多数宿主不会自动给 teammate 加载 role 文件。

## Files

| File | What it contains | When to read |
|---|---|---|
| [workflow.md](workflow.md) | 流程图（mermaid）、逐步协议、集成规则、Final Report 格式 | 第一次派发前——完整剧本 |
| [bind.md](bind.md) | 资源约束、行为约束、失败处理与降级模式 | 触到上限、处理失败、需要降级时 |
| [dependencies.yaml](dependencies.yaml) | 技能与工具依赖，含 required 标记与来源 | Step 0 预检时 |
| [roles/](roles/) | 8 个角色的职责、验收标准、边界、输出 schema、内联 persona | 派发该角色前 |
