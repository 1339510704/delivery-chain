# openJiuwen 集成状态（2026-12-18 本机实测）

这版 v1.2.0 原包只在 `integrations/JIUWEN.md` 写了接入说明，代码里**没有真正的 SDK 调用**。本轮把旧仓库 `delivery-chain/src/ojw_bridge.py` 里已经验证过的真实接入层搬了进来，接到了工作台。

## 真实状态：4 项真 SDK + 2 项本机降级

| 组件 | 状态 | 实测证据 |
|---|---|---|
| agent-core | **real_sdk** | `app/tool_registry.py` 里 12 个工具全部绑成 ToolCard + LocalFunction，调用时 `transport=openjiuwen_toolcard`；probe 走真排程，返回 SAP 300 测试机真实订单的三档交期（2026-12-21 实测 400000227273 → 11/16、11/16、11/17，把握度 0.75） |
| agent-memory | **real_sdk** | jiuwen_memory add + 关键词/向量混合 search 真实跑通，probe 命中 1 条 |
| JiuwenSwarm | **real_sdk** | 读到包内 agent_template manifest，团队契约校验 valid=True，7+1 共 8 个 Agent |
| agent-protocol | **real_sdk** | MCP JSON-RPC tools/call 真实调用 |
| agent-gateway | local_fallback | 未起 AgentServer，走 E2A 消息契约（重服务，不强求） |
| SkillHub | local_fallback | 只做 SKILL.md frontmatter 规范校验，未起 MySQL+MinIO（重服务，不强求） |

**不虚报**：界面「Agent 协作」页直接显示 4/6 真实 SDK 和每项调用次数，每项都能点「核验」发起真实调用看返回。

## 怎么验

1. 双击 `run_windows.bat` 启动，打开 http://127.0.0.1:8765
2. 左侧「Agent 协作」→ 顶部 openJiuwen 卡片，看到「4/6 项真实 SDK」
3. 点任意组件「核验」，看真实返回：
   - agent-core → 窗口计算结果
   - agent-memory → 写入一条记忆并检索命中
   - JiuwenSwarm → 团队契约 valid=True

REST 也能查：
```
GET  /api/ojw/status      # 组件状态 + 调用日志
POST /api/ojw/probe       # {"component":"agent_core"} 发起真实调用
POST /api/ojw/memory      # {"text":"...","query":"..."} 写记忆并检索
```

## 依赖说明

- SDK 位置：`<SDK 解压目录>\`（在**项目外**，不计入作品代码量）。
- `ojw_bridge.py` 优先用环境变量 `OJW_DEPS` 指向SDK；没装时自动降级，Demo 仍能跑，界面会如实显示降级。
- 本机已装：openjiuwen 0.1.21 / workswarm 0.2.9（import 名 jiuwenswarm）/ jiuwenmemory 0.2.1。
- 生态资产：`agents/skills/paper-box-scheduling/`（排程 Skill，自带 `run_demo.py --selftest`，本轮实测通过）。

## 没做到什么（不假装做到）

- 没有部署 AgentOS 分布式运行时——按方案里「先用 Agent Core + JiuwenSwarm，Agent Runtime 留给未来」的边界，这是既定取舍，不是遗漏。
- 没有飞书交互式机器人闭环（需应用凭证和回调地址）。
- 没有真正的 7+1 Agent 大模型多轮协作演示——包里是职责契约+团队 manifest 校验，需要模型 Key 才能跑真实对话。
