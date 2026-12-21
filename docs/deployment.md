# 部署说明

## 1. 环境
本地工作台：Python 3.11+，Windows 10/11、macOS或Linux。标准库启动无需第三方Python依赖。Docker可选。JiuwenSwarm CLI当前官方文档要求Python 3.11+，并需联网安装`workswarm`；建议独立虚拟环境。

## 2. 启动步骤
Windows双击`run_windows.bat`；macOS/Linux执行`./run_mac_linux.sh`。访问`http://127.0.0.1:8765`。运行`python scripts/doctor.py`检查环境。

启动约 2 秒（2026-12-21 实测 1.7 秒）。openJiuwen SDK 导入要 20 秒上下，已挪到后台线程：服务先起来，工具先走本地实现（结果一致），绑好后自动切 ToolCard 通道。`GET /api/agent/capabilities` 的 `sdk_state` 如实报 `pending`/`ready`/`unavailable`。

## 3. 配置
**什么都不配也能跑。** SAP 和 OA 都是内网测试机，多数人拿不到权限。不配的情况下，「Agent 调度」页照样能完整演示：订单读仓库自带 `data/orders.csv`，排程跑的还是 `engine/` 那一套真算法（工序级有限产能 + 模拟退火），三档交期和把握度都是真算出来的。返回里 `mode=local_demo`、`source` 写明「仓库自带演示订单，非 SAP 真表」，不冒充。配好 `config/sap.json` 后自动切回 SAP 真表，代码不用改。

以下三项都是可选的：
- 模型：工作台模型页填写OpenAI兼容API地址、模型名和密钥；配置存于本机`config/model.json`。不要将该文件提交Git。
- 飞书：快速通知使用自定义机器人Webhook；交互Agent建议由JiuwenSwarm官方飞书渠道接收消息，再调用交付链MCP工具。
- 企业系统：复制`config/connections.json`模板并填入接口地址、认证方式和数据映射；生产部署应使用环境变量/密钥管理服务，不要将密码写入版本库。

## 4. JiuwenSwarm
Windows运行`scripts/install_jiuwenswarm_windows.bat`，安装后运行`scripts/start_jiuwenswarm_windows.bat`。首次启动打开`http://localhost:5173`配置模型。随后在JiuwenSwarm的MCP配置界面注册`integrations/mcp_server.py`，命令为Python解释器，参数为该脚本绝对路径，工作目录为项目根目录。MCP配置字段可能随Swarm版本变化，请以安装版本的配置界面/官方文档为准。

## 5. 飞书应用
1. 飞书开放平台创建企业自建应用并启用机器人。
2. 配置消息接收事件与所需权限，设置事件订阅回调URL。
3. 生产回调需要公网可达HTTPS地址或企业内网可达的安全网关；本地`127.0.0.1`不能直接作为公网回调。
4. 将App ID、App Secret、Verification Token、Encrypt Key存放在安全配置中。
5. 在JiuwenSwarm渠道设置中启用飞书并完成验证；交付链工具通过MCP注册。

## 6. 企业系统接入
REST/OData：填写endpoint、认证和分页/字段映射。SAP RFC：需SAP NetWeaver RFC SDK、PyRFC兼容版本、SAP授权账号及网络访问。SQL：只读账号、白名单视图、只读事务。MES/WMS/TMS/OA/帆软：需要具体版本的接口文档、测试环境和账号。连接测试未成功前，状态必须保持“待配置”。

## 7. Docker
`docker compose up --build`，访问`http://localhost:8765`。生产部署需配置反向代理HTTPS、身份认证、访问控制、备份和日志轮转；当前compose仅用于本地演示。

## 8. 示例体验
打开询单决策页，修改数量、要求日期、物料状态和可用工时，点击“运行交期评估”；进入订单跟踪可新增事件；系统连接页测试Mock；模型页配置模型API；MCP可独立通过stdio调用。

## 9. 常见问题
- 页面打不开：检查服务终端是否启动、8765端口是否被占用。
- Python版本低：安装Python 3.11+。
- JiuwenSwarm安装失败：检查Python、网络、镜像源与官方包版本；本地工作台不依赖Swarm也可运行。
- MCP不显示：检查MCP配置的解释器、脚本绝对路径和工作目录。
- 飞书回调失败：检查公网HTTPS、事件订阅、权限和Verification Token。
- 企业系统连接失败：确认网络、接口版本、认证和目标系统授权；Mock状态不代表真实连通。
