# -*- coding: utf-8 -*-
"""图表层单测：保证 MCP / 网页里出的图是真能看、不糊、不叠字。

锁住四件事：
1. 文字不互相压住、不出画布 —— 排版是算出来的，肉眼验不了所有组合，
   这里用估算包围盒两两比，改了坐标就会红
2. SVG 是合法 XML，PNG 能被 Pillow 正常打开且尺寸等于 spec × scale
3. 图里真的画上了数据（机台名、订单号、步骤名都在）
4. MCP 的 image 内容块是标准结构，base64 能还原成原图
"""
import base64
import io
import os
import sys
import unicodedata
import unittest
import xml.dom.minidom
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.model import load_orders, load_resources, load_routing, build_ops
from engine import rough, optimizer
from app import charts as C

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")

STEPS = [
    {"tool": "sap_check", "why": "先确认 SAP 通不通", "ok": True,
     "mode": "real_sdk", "ms": 210, "summary": "连通"},
    {"tool": "engine_insert_scenarios", "why": "插单三方案算代价", "ok": True,
     "mode": "local_demo", "ms": 1830, "summary": "A/C 在前沿"},
    {"tool": "local_run_schedule", "why": "真排程定三档交期", "ok": False,
     "mode": "local_demo", "ms": 2410, "error": "排不上"},
]


def _width(s, size):
    """粗估文字宽度：全角按字号，半角按 0.55 倍。宁可估宽一点，漏判比误判糟。"""
    total = 0.0
    for ch in s:
        total += size if unicodedata.east_asian_width(ch) in ("W", "F") else size * 0.55
    return total


def _bbox(o):
    w = _width(o["s"], o["size"])
    h = o["size"] * 1.35
    x = o["x"]
    if o["anchor"] == "middle":
        x -= w / 2
    elif o["anchor"] == "end":
        x -= w
    return (x, o["y"] - h / 2, x + w, o["y"] + h / 2)


def _texts(s):
    return [o for o in s["ops"] if o["t"] == "text"]


def _overlap(a, b, pad=1.0):
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ox = min(ax1, bx1) - max(ax0, bx0)
    oy = min(ay1, by1) - max(ay0, by0)
    return ox > pad and oy > pad


def _build_all():
    """用仓库自带的演示订单把三张图都建出来。"""
    orders = load_orders(os.path.join(DATA, "orders.csv"))
    resources = load_resources(os.path.join(DATA, "resources.csv"))
    routing = load_routing(os.path.join(DATA, "routing.csv"))
    ops = build_ops(orders, routing)
    ws = date(2026, 11, 16)
    opt = optimizer.optimize(orders, ops, resources, ws, horizon_days=10,
                             iters=200, routing=routing)
    names = {c: r.name for c, r in resources.items()}
    _, ratios = rough.feasible_window(orders[0], orders, ops, resources, ws)
    return {
        "rccp": C.chart_for_rccp(ratios, names=names, week_label="基准周 2026-11-16"),
        "gantt": C.chart_for_gantt(opt["machines"], week_start=ws,
                                   subtitle="7 张单 / 5 台瓶颈机台　成本 2136.7"),
        "flow": C.chart_for_flow(STEPS, question="新叶饮料 8 万只箱子下周三能交吗",
                                 intent_label="交期承诺", total_ms=4450),
    }


class TestCharts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.specs = _build_all()

    # ---------------------------------------------------------- 排版
    def test_text_never_overlaps(self):
        """三张图里任意两段文字都不能压住 —— 改坐标最容易踩这个。"""
        for name, s in self.specs.items():
            boxes = [(o["s"], _bbox(o)) for o in _texts(s)]
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    (sa, ba), (sb, bb) = boxes[i], boxes[j]
                    self.assertFalse(
                        _overlap(ba, bb),
                        "%s 图里「%s」和「%s」压住了：%r vs %r" % (name, sa, sb, ba, bb))

    def test_text_inside_canvas(self):
        """文字不能跑出画布 —— 跑出去就被裁掉，PNG 里直接少一块。"""
        for name, s in self.specs.items():
            for o in _texts(s):
                x0, y0, x1, y1 = _bbox(o)
                self.assertGreaterEqual(x0, -2, "%s「%s」左边出界" % (name, o["s"]))
                self.assertLessEqual(x1, s["w"] + 2, "%s「%s」右边出界" % (name, o["s"]))
                self.assertGreaterEqual(y0, -2, "%s「%s」上边出界" % (name, o["s"]))
                self.assertLessEqual(y1, s["h"] + 2, "%s「%s」下边出界" % (name, o["s"]))

    def test_no_duplicate_text_position(self):
        """同一张图里不许两段文字起点完全一样 —— 那一定是漏改的旧文案。"""
        for name, s in self.specs.items():
            seen = set()
            for o in _texts(s):
                key = (round(o["x"]), round(o["y"]), o["anchor"])
                self.assertNotIn(key, seen, "%s 图里有两段文字落在同一点 %r" % (name, key))
                seen.add(key)

    # ---------------------------------------------------------- 格式
    def test_svg_is_valid_xml(self):
        for name, s in self.specs.items():
            svg = C.to_svg(s)
            xml.dom.minidom.parseString(svg)   # 不合法会抛异常
            self.assertIn("<svg", svg)
            self.assertIn("</svg>", svg)

    def test_png_opens_with_right_size(self):
        from PIL import Image
        for name, s in self.specs.items():
            png = C.to_png(s, scale=2)
            im = Image.open(io.BytesIO(png))
            self.assertEqual(im.size, (s["w"] * 2, s["h"] * 2), "%s 图尺寸不对" % name)
            self.assertEqual(im.format, "PNG")

    def test_png_actually_has_content(self):
        """背景是一整片纯色，有内容就一定会出现很多种颜色。"""
        from PIL import Image
        for name, s in self.specs.items():
            im = Image.open(io.BytesIO(C.to_png(s, scale=1))).convert("RGB")
            colors = im.getcolors(maxcolors=200000) or []
            self.assertGreater(len(colors), 50, "%s 图几乎是空白的" % name)

    # ---------------------------------------------------------- 内容
    def test_rccp_draws_every_machine(self):
        s = self.specs["rccp"]
        joined = " ".join(o["s"] for o in _texts(s))
        for code in ("W1", "P1", "P2", "D1", "G1"):
            self.assertIn(code, joined, "RCCP 图里少了机台 %s" % code)
        self.assertIn("85%", joined, "红线没画出来")

    def test_gantt_draws_jobs(self):
        s = self.specs["gantt"]
        joined = " ".join(o["s"] for o in _texts(s))
        self.assertIn("W1", joined)
        self.assertIn("换型", joined)
        # 工序块（有填充色的 rect）必须存在
        blocks = [o for o in s["ops"] if o["t"] == "rect" and o["fill"] and o["h"] <= 32]
        self.assertGreater(len(blocks), 10, "甘特图里几乎没有工序块")

    def test_flow_draws_every_step(self):
        s = self.specs["flow"]
        joined = " ".join(o["s"] for o in _texts(s))
        for st in STEPS:
            self.assertIn(st["tool"], joined, "流程图里少了步骤 %s" % st["tool"])
        self.assertIn("答复单", joined)
        self.assertIn("失败", joined, "失败步骤没有标出来")

    # ---------------------------------------------------------- MCP 出口
    def test_image_block_is_standard(self):
        s = self.specs["rccp"]
        block = C.as_image_block(s, fmt="png")
        self.assertEqual(block["type"], "image")
        self.assertEqual(block["mimeType"], "image/png")
        raw = base64.b64decode(block["data"])
        self.assertTrue(raw.startswith(b"\x89PNG"), "base64 还原出来不是 PNG")
        from PIL import Image
        Image.open(io.BytesIO(raw)).verify()

    def test_svg_block_mime(self):
        block = C.as_image_block(self.specs["rccp"], fmt="svg")
        self.assertEqual(block["mimeType"], "image/svg+xml")
        self.assertIn(b"<svg", base64.b64decode(block["data"]))

    def test_empty_machines_does_not_crash(self):
        """排不上任何工序时要给一张说明图，不能抛异常把整个工具调用搞挂。"""
        s = C.chart_for_gantt({}, week_start=date(2026, 11, 16))
        self.assertGreater(s["w"], 0)
        self.assertIn("没有排上", " ".join(o["s"] for o in _texts(s)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
