# -*- coding: utf-8 -*-
"""SAP S/4HANA OData 模拟服务（用于本地演示与集成测试）。

真实项目里这一层是 SAP 网关（/sap/opu/odata/sap/...），本文件用 Flask 复刻
同样的 URL 形态、OData V2 报文结构和字段名，让适配器代码可以「原样」指向真实 SAP，
只需要改 base_url 与认证方式。

启动：python integrations/sap_mock.py   ->  http://127.0.0.1:5010

覆盖的真实接口形态：
- GET  /sap/opu/odata/sap/API_SALES_ORDER_SRV/$metadata
- GET  /sap/opu/odata/sap/API_SALES_ORDER_SRV/A_SalesOrder?$filter=...&$top=...
- GET  /sap/opu/odata/sap/API_SALES_ORDER_SRV/A_SalesOrder('0000010234')
- PATCH /sap/opu/odata/sap/API_SALES_ORDER_SRV/A_SalesOrder('0000010234')
- GET  /sap/opu/odata/sap/API_MATERIAL_STOCK_SRV/A_MatlStkInAcctMod?$filter=...
- GET  /sap/log        调试用：最近请求流水
- POST /sap/reset      调试用：重置演示数据
"""
from __future__ import annotations

import json
import time
from collections import deque
from pathlib import Path

from flask import Flask, Response, jsonify, request

BASE = Path(__file__).resolve().parent
STORE = BASE / "sap_mock_store.json"
LOG = deque(maxlen=300)

SERVICE = "/sap/opu/odata/sap/API_SALES_ORDER_SRV"
STOCK_SERVICE = "/sap/opu/odata/sap/API_MATERIAL_STOCK_SRV"

SEED = [
    {
        "SalesOrder": "0000010234", "SalesOrderType": "ZOR", "SoldToParty": "C-10023",
        "CustomerName": "华润万家", "Material": "MAT-CB-3B-2000",
        "MaterialName": "三层瓦楞天地盖 B楞 2000mm", "OrderQuantity": "60000",
        "SalesUnit": "PC", "RequestedDeliveryDate": "2026-11-23",
        "DeliveryPriority": "02", "ProductionPlant": "1000",
        "ScheduleLineDate": "2026-11-23", "NetPrice": "1.85", "Currency": "CNY",
        "PlantName": "华南纸箱厂", "SalesRep": "李明",
    },
    {
        "SalesOrder": "0000010235", "SalesOrderType": "ZOR", "SoldToParty": "C-10088",
        "CustomerName": "永辉超市", "Material": "MAT-CB-5C-2300",
        "MaterialName": "五层瓦楞外箱 C楞 2300mm", "OrderQuantity": "42000",
        "SalesUnit": "PC", "RequestedDeliveryDate": "2026-11-24",
        "DeliveryPriority": "03", "ProductionPlant": "1000",
        "ScheduleLineDate": "2026-11-24", "NetPrice": "2.40", "Currency": "CNY",
        "PlantName": "华南纸箱厂", "SalesRep": "王芳",
    },
    {
        "SalesOrder": "0000010236", "SalesOrderType": "ZOR", "SoldToParty": "C-10051",
        "CustomerName": "美的集团", "Material": "MAT-CB-5C-2100",
        "MaterialName": "五层瓦楞天地盖 C楞 2100mm", "OrderQuantity": "30000",
        "SalesUnit": "PC", "RequestedDeliveryDate": "2026-11-22",
        "DeliveryPriority": "01", "ProductionPlant": "1000",
        "ScheduleLineDate": "2026-11-22", "NetPrice": "3.10", "Currency": "CNY",
        "PlantName": "华南纸箱厂", "SalesRep": "张伟",
    },
]


def _load() -> list[dict]:
    if STORE.exists():
        try:
            return json.loads(STORE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return json.loads(json.dumps(SEED))


def _save(rows: list[dict]):
    STORE.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


app = Flask(__name__)


def _log(method: str, path: str, body=None, status: int = 200, note: str = ""):
    LOG.appendleft({
        "ts": time.time(), "time": time.strftime("%H:%M:%S"),
        "method": method, "path": path,
        "body": (json.dumps(body, ensure_ascii=False) if body else "")[:300],
        "status": status, "note": note,
    })


def _odata(items, count=None):
    return jsonify({"d": {"results": items, "__count": str(count if count is not None else len(items))}})


def _match_filter(row: dict, flt: str) -> bool:
    """支持 $filter=Field eq 'value' / Field ge 'value' 的极简解析。"""
    import re
    if not flt:
        return True
    ok = True
    for m in re.finditer(r"(\w+)\s+(eq|ne|ge|le|gt|lt)\s+'?([^'\s)]+)'?", flt):
        field, op, val = m.group(1), m.group(2), m.group(3)
        cur = str(row.get(field, ""))
        if op == "eq":
            ok &= cur == val
        elif op == "ne":
            ok &= cur != val
        elif op == "ge":
            ok &= cur >= val
        elif op == "le":
            ok &= cur <= val
        elif op == "gt":
            ok &= cur > val
        elif op == "lt":
            ok &= cur < val
    return ok


@app.get(SERVICE + "/$metadata")
def metadata():
    xml = """<?xml version="1.0" encoding="utf-8"?>
<edmx:Edmx Version="1.0" xmlns:edmx="http://schemas.microsoft.com/ado/2007/06/edmx">
  <edmx:DataServices m:DataServiceVersion="2.0">
    <Schema Namespace="API_SALES_ORDER_SRV" xmlns="http://schemas.microsoft.com/ado/2006/04/edm">
      <EntityType Name="A_SalesOrder">
        <Key><PropertyRef Name="SalesOrder"/></Key>
        <Property Name="SalesOrder" Type="Edm.String" Nullable="false"/>
        <Property Name="SoldToParty" Type="Edm.String"/>
        <Property Name="RequestedDeliveryDate" Type="Edm.DateTime"/>
        <Property Name="DeliveryPriority" Type="Edm.String"/>
        <Property Name="ProductionPlant" Type="Edm.String"/>
      </EntityType>
      <EntityContainer Name="API_SALES_ORDER_SRV_Entities"/>
    </Schema>
  </edmx:DataServices>
</edmx:Edmx>"""
    _log("GET", "/$metadata")
    return Response(xml, mimetype="application/xml")


@app.get(SERVICE + "/A_SalesOrder")
def list_sales_orders():
    rows = _load()
    flt = request.args.get("$filter", "")
    top = int(request.args.get("$top", 100))
    out = [r for r in rows if _match_filter(r, flt)][:top]
    _log("GET", "/A_SalesOrder", {"$filter": flt, "$top": top}, 200,
         f"命中 {len(out)} 条")
    return _odata(out, len(out))


@app.get(SERVICE + "/A_SalesOrder('<oid>')")
def get_sales_order(oid):
    row = next((r for r in _load() if r["SalesOrder"] == oid), None)
    if not row:
        _log("GET", f"/A_SalesOrder('{oid}')", None, 404, "未找到")
        return jsonify({"error": {"code": "404", "message": f"SalesOrder {oid} not found"}}), 404
    _log("GET", f"/A_SalesOrder('{oid}')")
    return jsonify({"d": row})


@app.patch(SERVICE + "/A_SalesOrder('<oid>')")
def patch_sales_order(oid):
    """回写交期：等价于 BAPI_SALESORDER_CHANGE 更新计划行日期。"""
    body = request.get_json(silent=True) or {}
    payload = body.get("d", body)
    rows = _load()
    row = next((r for r in rows if r["SalesOrder"] == oid), None)
    if not row:
        _log("PATCH", f"/A_SalesOrder('{oid}')", payload, 404, "未找到")
        return jsonify({"error": {"code": "404", "message": "not found"}}), 404
    updated = {}
    for k in ("RequestedDeliveryDate", "ScheduleLineDate", "DeliveryPriority"):
        if k in payload:
            row[k] = payload[k]
            updated[k] = payload[k]
    row["LastChangedAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
    row["LastChangedBy"] = "DELIVERY-CHAIN"
    _save(rows)
    _log("PATCH", f"/A_SalesOrder('{oid}')", updated, 200,
         "已回写 " + ", ".join(f"{k}={v}" for k, v in updated.items()))
    return Response(status=204)


@app.get(STOCK_SERVICE + "/A_MatlStkInAcctMod")
def material_stock():
    """可用库存（等价 CO09 / BAPI_MATERIAL_AVAILABILITY 的简化版）。"""
    mat = request.args.get("$filter", "")
    stock = [
        {"Material": "MAT-CB-3B-2000", "Plant": "1000", "UnrestrictedStock": "38",
         "Unit": "TO", "MaterialName": "120g 原纸（B楞用）"},
        {"Material": "MAT-CB-5C-2300", "Plant": "1000", "UnrestrictedStock": "12",
         "Unit": "TO", "MaterialName": "120g 原纸（C楞用）"},
        {"Material": "MAT-CB-5C-2100", "Plant": "1000", "UnrestrictedStock": "5",
         "Unit": "TO", "MaterialName": "140g 替代原纸"},
    ]
    out = [s for s in stock if _match_filter(s, mat)] or stock
    _log("GET", "/A_MatlStkInAcctMod", {"$filter": mat}, 200, f"库存 {len(out)} 条")
    return _odata(out)


@app.get("/sap/log")
def get_log():
    return jsonify({"requests": list(LOG)[:100], "count": len(LOG)})


@app.post("/sap/reset")
def reset():
    _save(json.loads(json.dumps(SEED)))
    LOG.clear()
    _log("POST", "/sap/reset", None, 200, "演示数据已重置")
    return jsonify({"ok": True, "orders": len(SEED)})


@app.get("/health")
def health():
    return jsonify({"service": "SAP S/4HANA OData Mock", "version": "2025-06-18",
                    "service_path": SERVICE, "orders": len(_load()),
                    "ok": True})


if __name__ == "__main__":
    if not STORE.exists():
        _save(json.loads(json.dumps(SEED)))
    print("SAP OData Mock: http://127.0.0.1:5010")
    print(f"  销售订单服务: {SERVICE}/A_SalesOrder")
    app.run(host="127.0.0.1", port=5010, debug=False)
