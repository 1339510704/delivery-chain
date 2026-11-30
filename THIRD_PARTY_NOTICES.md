# 第三方依赖声明

本作品主体代码（排程引擎、Agent 编排、交期答复算法）为原创，第三方代码占比远低于 30%。

## 运行依赖

| 依赖 | 版本 | 许可 | 用途 |
|---|---|---|---|
| Flask | 3.x | BSD-3-Clause | Web Demo 服务（仅 Demo 层使用） |
| Werkzeug | 3.x | BSD-3-Clause | Flask 依赖 |
| Jinja2 | 3.x | BSD-3-Clause | Flask 依赖 |

## 标准库（无第三方许可）

Python 3.10+ 自带的 `csv`、`dataclasses`、`datetime`、`sqlite3`、`json`、`argparse`、`pathlib` 等，用于排程算法和数据存储。

## openJiuwen 生态组件

本项目按 openJiuwen 生态接口设计，引用其公开 API 契约（JiuwenSwarm / agent-memory / agent-protocol / agent-gateway / SkillHub / agent-core），未复制其源代码。相关组件由 openJiuwen 项目方按其各自许可发布。

## 前端

原生 HTML/CSS/JavaScript，无前端框架、无构建工具、无第三方 CDN 资源。
