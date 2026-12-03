# SAP OData 连接器（可复用资产：Connector）

## 功能

把 SAP S/4HANA 的销售订单与计划行，与任意交期承诺 / 排程系统双向连接：

- **拉单**：通过 OData 读取 `A_SalesOrder` 及 `A_SalesOrderScheduleLine`，转成统一订单结构。
- **回写**：把系统算出的交期写回 `RequestedDeliveryDate` / `ScheduleLineDate`（等价 VBEP-EDATU）。
- **字段映射**：内置映射表，可在界面上查看，也可在代码里覆盖。

## 三种模式

| 模式 | 用途 |
|---|---|
| `mock` | 本地 S/4HANA 模拟（`sap_mock.py`，端口 5010），无需真实系统授权 |
| `odata` | 指向真实 S/4HANA OData 网关，需填写地址、Client、用户名与 Token |
| `csv` | 离线文件交换，适合无网络环境 |

## 输入 / 输出

```python
from sap_adapter import SapAdapter

adapter = SapAdapter(mode="mock", base_url="http://127.0.0.1:5010")
orders = adapter.pull_sales_orders()          # -> list[dict]，统一订单结构
result = adapter.write_confirmed_dates([      # -> dict，回写结果与审计
    {"order_id": "20261100187", "item": "00010", "date": "2026-11-19"}
])
```

统一订单字段：`order_id, customer, material, qty, requested_date, priority, status`。

## 依赖

Python 3.10+ 标准库；`requests`（仅 odata 模式需要）。Apache-2.0。

## 复用价值

连接器不依赖本项目的排程算法或 Agent 框架，任何需要对接 SAP 销售订单的 Agent 都可独立使用。
`@dataclass` 配置对象可覆盖字段映射与端点，便于适配不同 S/4HANA 版本。
