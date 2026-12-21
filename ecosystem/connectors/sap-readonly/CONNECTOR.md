# SAP 只读连接器

把 SAP 的读能力包成 Agent 能直接调的工具。只读，不写业务表、不激活对象、不跑写 BAPI。

## 它解决什么问题

做交付排程绕不开 SAP：要知道有哪些生产订单、净需求缺什么、物料什么状态。
但这些查询如果每次都要人开 SAP GUI 抄，Agent 就永远是"聊天机器人"。

这个连接器做的事很简单：**让 Agent 自己去 SAP 取数，取完还能说清数据从哪来。**

## 能力

| 能力 | 方法 | 说明 |
|---|---|---|
| 连通自检 | `test()` | 返回能否连上、用的哪条通道、耗时。界面上的"SAP 状态灯"就是它 |
| 只读查表 | `query_table(table, ...)` | 只允许 `allowed_tables` 白名单内的表 |
| 按能力取数 | `call(capability)` | 按 `routes` 映射到具体表，如 `erp.order.read` → `vbak` |

白名单默认：`mara` `makt` `t000` `vbak` `vbap` `mcard`
路由默认：`erp.order.read` → `vbak`，`erp.material.read` → `mara`，`erp.inventory.read` → `mard`

## 两条通道

| 通道 | 文件 | 什么时候用 |
|---|---|---|
| sapcli（推荐） | `connectors/sap_adt.py` | 走 SAP ADT 的官方 CLI，封装了 CSRF/会话/认证，**不需要 PyRFC 和 NetWeaver RFC SDK** |
| PyRFC | `connectors/sap_rfc.py` | 装了 PyRFC 的环境用这条，能调 RFC 函数 |

实测结论：本测试机的 ADT **不接受 Basic 认证**，裸 urllib 直接发会 401，sapcli 能通。所以默认走 sapcli。

## 怎么配

复制 `config/sap.example.json` 为 `config/sap.json` 填真实值。
也可以用环境变量覆盖：`SAP_ASHOST` / `SAP_CLIENT` / `SAP_USER` / `SAP_PASSWORD` 等。

凭证只存本机。`config/sap.json` 已在 `.gitignore` 里，不会被提交。

## 自己验一下

```bash
python -c "import connectors.sap_adt as s; print(s.SapAdtConnector().test())"
```

返回 `ok: true` 说明通了。返回 401 先看下面这条。

## 踩过的坑

- **SAP 用户名必须大写**。小写会在 ADT 接口返回 401，而且报错信息不会告诉你是大小写问题。
- 测试机 ADT 不吃 Basic 认证，别用裸 HTTP 请求去试，会误判成"连不上"。
- `allowed_tables` 是白名单不是黑名单：不在里面的表查不到，这是故意的。

## 边界

- 只读。写回单走的是另一条路（`business_closure.py` 的 BAPI 写回 + 审批 + 审计 + 回滚），不在这里。
- 连不上时上层会降级到仓库自带的 `data/orders.csv`，返回里标 `mode=local_demo`，不冒充真表。

## 实现在哪

- `connectors/sap_adt.py`（sapcli 通道）
- `connectors/sap_rfc.py`（PyRFC 通道）
- `connectors/base.py`（统一结果格式 `ConnectorResult`）
