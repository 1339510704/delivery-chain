# agents/ 目录说明

这里放三类生态资产，**目录边界别混**：

```
agents/
├── manifest.json              # ① 本项目内部角色索引（8 个角色，给 app/server.py 的 /api/agents 用）
├── skills/paper-box-scheduling/   # ② 单技能资产（app/ojw_bridge.py 的 skillhub 核验直接读这里）
├── delivery-chain/            # ③ 官方 agent_group 专家团包（目录名 = manifest.name）
│   ├── manifest.json
│   ├── README.md
│   ├── agents/{leader,intake,business,pricing,material,scheduler,reply,exception}/
│   └── skills/paper-box-scheduling/   # 专家团共享技能副本
└── swarmskills/
    └── paper-box-scheduling-team/     # ④ 官方 SwarmSkill 五文件包
```

## 为什么有两个 manifest.json

| 文件 | 谁读它 | 格式 |
|---|---|---|
| `agents/manifest.json` | 本项目 `app/server.py`（`/api/agents`）与 `tests/test_platform.py` | 8 元素 JSON 数组，元素为 `{name, role}` |
| `agents/delivery-chain/manifest.json` | openJiuwen/JiuwenSwarm 官方加载器 | `package_type: agent_group` 对象 |

两者用途不同，不能互相替代。前者是项目内的角色说明表，后者才是官方包清单；
把数组塞进 `delivery-chain/manifest.json` 会被加载器直接判为非法（必须是 JSON 对象）。

## 专家团包校验

```bash
python "C:\Users\蜀黎\AppData\Local\Programs\Python\Python313\Lib\site-packages\jiuwenswarm\resources\agent\workspace\skills\agent-group-creator\scripts\register_group.py" --validate-only "<本目录>/delivery-chain"
```

必须看到 `RESULT: PASS (8 agents)`。脚本会检查：README.md 存在、无符号链接、无 `[TODO` 残留、
每个 SKILL.md 的 frontmatter `name` 等于目录名、再用官方 `load_agent_group_package` 真加载一遍。

> 本机如果跑这个命令报 `No module named 'portalocker'` / `'pymilvus'` / `'opentelemetry.semconv'`，
> 那是 site-packages 的 pip 安装残缺（缺若干第三方包），**不是包本身有问题**：
> 脚本 `main()` 在导入注册模块时就会断。依赖装全的机器上直接跑即可，结果应当一致。
> 残缺环境下的等效做法见 `ecosystem/ecosystem_report.md` §4：调脚本自带的 `validate_package_content()`
> 再调同一个 `load_agent_group_package()`，一样能拿到 `RESULT: PASS (8 agents)`。

## SwarmSkill 校验

```bash
python "C:\Users\蜀黎\AppData\Local\Programs\Python\Python313\Lib\site-packages\jiuwenswarm\resources\agent\workspace\skills\swarmskill-creator\scripts\validate_swarmskill.py" "<本目录>/swarmskills/paper-box-scheduling-team"
```

必须 0 error。

## 安装位置

专家团装到 JiuwenSwarm 用户工作区：

```
<JiuwenSwarm 用户工作区>/.agent_teams/agent_groups/local/delivery-chain/
```

即把 `agents/delivery-chain/` 整个目录复制过去，**目录名保持 `delivery-chain`**。
不要把 `agents/` 直接丢进 `agent_groups/`：官方扫描只认 `agent_groups/` 的直接子目录，
`agents/` 这层没有 `package_type=agent_group` 的清单，会被静默跳过。

## 重复资产说明

`agents/skills/paper-box-scheduling/` 与 `agents/delivery-chain/skills/paper-box-scheduling/`
是同一份技能的两处副本：前者被 `app/ojw_bridge.py` 的 skillhub 核验直接引用（路径写死在代码里），
后者是官方专家团包内的共享技能（加载器只认包内 `skills/`）。改动技能时两处要同步。
