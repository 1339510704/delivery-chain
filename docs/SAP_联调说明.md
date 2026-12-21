# SAP 300 测试机联调说明

这份说明只讲怎么把交付链接到 SAP 测试机，不碰正式机。

## 一、当前状态（2026-12-18 实测）

- 目标机：client 300，host `sap-test.example.internal:8000`，账号 `testuser`，凭证在本机 `~/.sapdev/config.json`。
- **当前这台电脑连不上**：TCP 8000 超时（`WSAETIMEDOUT 10035`），sapcli 也超时。
- 原因：300 测试机在公司内网，必须连 **CorpLink / 飞连 VPN** 才能到。当前飞连客户端已登录但 VPN 未连接（`vpn_status=0`），CorpLink 服务是停止状态，且当前用户不是管理员，无法从命令行拉起 LocalSystem 服务。
- 结论：真机联调被 VPN 卡住，不是代码问题。**连上飞连 VPN 后，下面命令可直接跑通。**

## 二、连上 VPN 后怎么验证

### 方式一：Web 工作台（最简单）

启动 `run_windows.bat` → 打开 http://127.0.0.1:8765 → 「系统连接」页 → 点「检测 SAP 连接」。
连通会显示「已连通」，没连 VPN 会显示「未连通 + 原因」，不会假报成功。

### 方式二：命令行自检（推荐，能查表）

```bash
# 用环境变量注入测试机凭证（密码从本机 ~/.sapdev/config.json 读，别写进作品包）
set SAP_ASHOST=sap-test.example.internal
set SAP_CLIENT=300
set SAP_USER=TESTUSER
set SAP_PASSWORD=<本机 config.json 里的密码>
set SAP_PORT=8000

python scripts/sap_link_test.py --verbose
python scripts/sap_link_test.py --table mara --where "mtart='WG02'" --rows 5
```

退出码：`0` 连通且认证通过；`1` 网络不可达（通常是没连 VPN）；`2` 认证/权限失败；`3` 配置缺失。

### 方式三：sapcli（能读源码、跑报表、查数）

```bash
sapcli --ashost sap-test.example.internal --sysnr 00 --client 300 --port 8000 --no-ssl \
       --user TESTUSER --password '<密码>' table read t000
```

用户名必须大写。别用 `cmd /c "...--password 'xxx'..."`（cmd 不剥单引号会撞锁账号），用 PowerShell 原生调用。

## 三、项目里新增了什么

- `connectors/sap_adt.py`：走 SAP HTTP/ADT 的只读连接器，用标准库 `urllib`，**不需要 PyRFC / NetWeaver RFC SDK**。
  - `test()`：访问 ADT discovery，判断连通+认证，失败降级不伪装。
  - `query_table()`：通过 datapreview 只读查表。
  - `call()`：能力名 → 白名单表路由，防注入，禁止写业务表。
- `config/sap.example.json`：连接配置模板（复制成 `sap.json` 填真实值；或用环境变量覆盖）。
- `app/server.py`：新增 `GET /api/sap/status`，Web 页「检测 SAP 连接」按钮调它。
- `tests/test_sap_connector.py`：4 项单元测试，验证配置加载、URL 拼装、缺主机降级、白名单拦截。

## 四、安全边界

- 只读：不写业务表、不激活对象、不跑能改数据的 BAPI。
- 凭证只放本机 `~/.sapdev/config.json` 或环境变量，`config/sap.json` 不要提交到公开仓库。
- 只连 300 测试机；正式机（client 800）不在本说明范围内，也不连。
