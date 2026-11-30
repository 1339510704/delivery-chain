# 交付链（Delivery Chain）

**纸箱厂交期答复智能体团队** —— 把"能不能接、哪天交"从 1–3 天压缩到 10 分钟。

openJiuwen 智能体创新大赛复赛作品。销售问交期时，7+1 个 Agent 协同跑完校验、商务、价格、物料、排程、答复，生成带前提条件和把握度的交期答复单；遇到插单等异常，通过 HOTS（人在回路）让计划专员做有代价的决策；每次偏差进入 RSI 闭环沉淀为规则。

## 快速开始

```bash
# 1. 安装依赖（仅 Flask，排程算法零第三方依赖）
pip install -r requirements.txt

# 2. 启动 Web Demo
python src/app.py

# 3. 浏览器打开
http://localhost:5000
```

命令行版本（不启动 Web 服务）：

```bash
cd agents/skills/paper-box-scheduling/scripts
python run_demo.py --order 20261100187
python run_demo.py --selftest
```

要求 Python 3.10+，无需 GPU，无需外部数据库。

## Demo 看什么

| 入口 | 内容 |
|---|---|
| 选择询单 → 生成交期答复单 | 左侧 7+1 Agent 协同消息流；右侧最早/最可能/最晚、把握度、前提条件、触发条件、风险项、瓶颈机台甘特图 |
| HOTS 人在回路决策 | 点「模拟急单插入」，异常 Agent 给出影响范围和三个选项（加价保交期／降级排队／拒单），计划专员选择后生成 V2 答复单 |
| RSI 自演进闭环 | 识别偏差信号 → 生成优化候选 → 审阅通过生效，规则落 SQLite，全程可追溯 |

## 架构

```
订单 → 接单 → 商务 → 价格 → 物料 → 排程(RCCP粗排+细排) → 答复单
                                      ↓ 异常
                                  HOTS 人工决策 → 局部重排 → V2
                                      ↓ 偏差
                                  RSI 信号 → 候选 → 规则生效
```

三层解耦，LLM 只做识别/转换，排程算法 100% 确定性执行：

- **识别层**：LLM 把询价转成结构化 JSON
- **算法层**：RCCP 粗排 + 瓶颈细排，纯 Python 标准库，单订单 < 50ms
- **协同层**：多 Agent 编排、HOTS 升级、RSI 信号沉淀

## openJiuwen 生态使用

| 组件 | 仓库 | 本项目用法 |
|---|---|---|
| JiuwenSwarm | jiuwenswarm | 7+1 Agent 编排、Skill 调用钩子 |
| agent-memory | agent-memory | RSI 偏差信号存储与混合检索 |
| agent-protocol | agent-protocol | MCP 工具 check_window / commit_order / check_load |
| agent-gateway | agent-gateway | Web Channel 接入 |
| SkillHub | skillhub | paper-box-scheduling 技能包发布复用 |
| agent-core | agent-core | Agent SDK 运行时 |

组件未安装时由本地实现兜底，接口保持不变，Demo 单机可跑。

## 目录结构

```
.
├── src/            Web Demo（Flask + 前端 + 排程引擎 + 模拟数据）
├── agents/         8 个 Agent 定义 + paper-box-scheduling 技能包
├── docs/           技术方案 v3
└── demo/           Demo 脚本
```

## 数据说明

全部为模拟数据，不含任何真实客户、订单、价格或个人信息。

## 许可

Apache-2.0，详见 LICENSE。第三方依赖声明见 THIRD_PARTY_NOTICES.md。
