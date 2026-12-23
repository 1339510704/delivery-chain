# -*- coding: utf-8 -*-
"""交付链原型：领域模型与参数。

只依赖 Python 标准库，方便评委直接运行。
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional
import csv
import os

# ---------- 全局参数（可按工厂校准） ----------
WEEK_START = date(2026, 11, 16)     # 演示周的周一
HORIZON_DAYS = 5                    # 演示周 5 个工作日
DAY_MINUTES = 480                   # 单班可用分钟
SLOT_RATIO = 0.08                   # 插单槽比例
LOAD_RED_LINE = 0.85                # 负荷红线
CHANGEOVER_MIN = 30                 # 换楞/换门幅时间
BOTTLENECKS = ("W1", "P1", "D1", "G1")  # 瓦线、水印、模切、粘箱

# 工艺路线：胶印先印面纸，再上瓦线；水印先成板，再印刷
ROUTES = {
    "water":  ["W1", "P1", "D1", "G1"],
    "offset": ["P2", "W1", "D1", "G1"],
}
RES_NAMES = {"W1": "瓦线", "P1": "水印", "P2": "胶印", "D1": "模切", "G1": "粘箱"}

@dataclass
class Resource:
    code: str
    name: str
    daily_minutes: int = DAY_MINUTES
    bottleneck: bool = True

@dataclass
class Order:
    id: str
    customer: str
    product: str
    print_type: str             # water=水印 / offset=胶印
    project_no: str             # 项目号：10=纸箱，20=造纸
    qty: int
    ups: int
    unfold_mm: int
    flute: str
    material: str
    colors: int
    due: date
    priority: int
    status: str                 # confirmed / new
    material_eta: Optional[date] = None
    customer_type: str = "regular"   # new=新客户（需核账期与折扣权限）/ regular=老客户

    @property
    def is_new_customer(self) -> bool:
        """新客户判定：以数据里的 customer_type 为准。

        旧实现是「客户名里含『新客户』三个字」，演示数据里客户叫新叶饮料、
        禾丰生鲜，永远不含这三个字，所以这条规则从来没命中过，商务审批节点
        只能靠「数量 ≥10 万只」的大单兜底才出现。
        """
        return self.customer_type == "new"

    @property
    def is_substitute_material(self) -> bool:
        """替代料场景：五层及以上瓦楞（段数 ≥5）才存在替代克重方案。

        旧实现是「material 里含 +」，而演示数据所有订单的 material 都是
        120+120+120 这种写法、全部含 +，结果这条规则对每张单都命中、
        每张都扣 8%，等于一个对所有订单恒定的折扣，没有区分能力。
        三层（面纸+芯纸+里纸）没有替代空间，五层（多两层芯纸）才有。
        """
        if not self.material:
            return False
        return len(self.material.split("+")) >= 5

    @property
    def meters(self) -> float:
        """瓦线生产米数 = 只数 / 拼版数 × 展开长度。"""
        return self.qty / self.ups * self.unfold_mm / 1000.0

    @property
    def sheets(self) -> float:
        """印刷/模切张数 = 只数 / 拼版数。"""
        return self.qty / self.ups

@dataclass
class Op:
    order_id: str
    resource: str
    minutes: int
    seq: int

@dataclass
class ScheduleEntry:
    order_id: str
    resource: str
    start: datetime
    end: datetime

@dataclass
class PromiseCard:
    order_id: str
    customer: str
    earliest: date
    likely: date
    latest: date
    confidence: float
    conditions: List[str] = field(default_factory=list)
    triggers: List[str] = field(default_factory=list)
    risks: List[str] = field(default_factory=list)
    schedule: List[ScheduleEntry] = field(default_factory=list)
    # 蒙特卡洛：三档日期的兑现概率与客户要求日达成率
    confidence_levels: Dict[str, float] = field(default_factory=dict)
    p_on_due: Optional[float] = None
    mc: Dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "order_id": self.order_id,
            "customer": self.customer,
            "earliest": self.earliest.isoformat(),
            "likely": self.likely.isoformat(),
            "latest": self.latest.isoformat(),
            "confidence": self.confidence,
            "confidence_levels": self.confidence_levels,
            "p_on_due": self.p_on_due,
            "mc": self.mc,
            "conditions": self.conditions,
            "triggers": self.triggers,
            "risks": self.risks,
            "schedule": [
                {"resource": e.resource, "start": e.start.isoformat(), "end": e.end.isoformat()}
                for e in self.schedule
            ],
        }

def _d(s: str) -> Optional[date]:
    s = (s or "").strip()
    return date.fromisoformat(s) if s else None

def load_orders(path: str) -> List[Order]:
    out = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            out.append(Order(
                id=row["id"].strip(),
                customer=row["customer"].strip(),
                product=row["product"].strip(),
                print_type=row.get("print_type", "water").strip(),
                project_no=row.get("project_no", "10").strip(),
                qty=int(row["qty"]),
                ups=int(row["ups"]),
                unfold_mm=int(row["unfold_mm"]),
                flute=row["flute"].strip(),
                material=row["material"].strip(),
                colors=int(row["colors"]),
                due=_d(row["due_date"]),
                priority=int(row["priority"]),
                status=row["status"].strip(),
                material_eta=_d(row.get("material_eta")),
                customer_type=(row.get("customer_type") or "regular").strip(),
            ))
    return out

def load_resources(path: str) -> Dict[str, Resource]:
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            r = Resource(
                code=row["code"].strip(),
                name=row["name"].strip(),
                daily_minutes=int(row.get("daily_minutes") or DAY_MINUTES),
                bottleneck=(row.get("bottleneck", "1").strip() == "1"),
            )
            out[r.code] = r
    return out

def load_routing(path: str) -> Dict[str, dict]:
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            out[row["resource"].strip()] = {
                "name": row["name"].strip(),
                "rate": float(row["rate"]),
                "unit": row["unit"].strip(),       # m/min、sheets/h、boxes/h
                "setup": int(row["setup_min"]),
                "basis": row.get("basis", "sheets").strip(),
            }
    return out

def build_ops(orders: List[Order], routing: Dict[str, dict]) -> Dict[str, List[Op]]:
    """按工艺路线展开工序。瓦线按米、印刷/模切按张、粘箱按只。"""
    result: Dict[str, List[Op]] = {}
    for o in orders:
        ops: List[Op] = []
        route = ROUTES.get(o.print_type, ROUTES["water"])
        for seq, code in enumerate(route, 1):
            r = routing.get(code)
            if not r:
                continue
            basis = r.get("basis", "sheets")
            qty = o.meters if basis == "meters" else (o.sheets if basis == "sheets" else o.qty)
            if r["unit"] == "m/min":
                minutes = qty / r["rate"] + r["setup"]
            else:
                minutes = qty / r["rate"] * 60 + r["setup"]
            ops.append(Op(o.id, code, int(round(minutes)), seq))
        result[o.id] = ops
    return result

def business_days(start: date, n: int) -> List[date]:
    days, d = [], start
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return days

def day_start(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 8, 0)

def minutes_to_time(d: date, minutes: int) -> datetime:
    return day_start(d) + timedelta(minutes=minutes)
