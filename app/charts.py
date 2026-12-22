# -*- coding: utf-8 -*-
"""图表层：把引擎结论画成图，一次绘制指令出两种格式。

设计意图
--------
同一份「绘制指令」（spec）走两个后端：

    SVG  —— 纯字符串，零依赖，浏览器直接用
    PNG  —— Pillow 绘制，MCP / 聊天客户端直接用

两个后端共用同一套坐标和调色板，所以网页里看到的图和 MCP 里返回的图
是同一张。要改样子只改这里，不用两头改。

为什么不用 matplotlib：它自带一套审美，中文字体要单独配，出来的图跟工作台
界面不是一个语言。Pillow 是逐笔画，颜色和圆角都跟网页一致。
"""
import base64
import io
import os

# ---------------------------------------------------------------- 调色板
# 与答辩 PPT、技术深度可视化页共用一套
BG = "#0A1220"
SURFACE = "#111C2E"
SURFACE2 = "#16233A"
LINE = "#22304A"
LINE_SOFT = "#1A2740"
TEXT = "#F3F7FB"
MUTED = "#A8BACD"
DIM = "#7C8FA6"
AMBER = "#E8A33D"
AMBER_DEEP = "#C98A2E"
TEAL = "#46C9B4"
RED = "#E4675F"
BLUE = "#6FA8F5"

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
]
FONT_BOLD_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    "/System/Library/Fonts/PingFang.ttc",
]


def _first_existing(paths):
    for p in paths:
        if os.path.exists(p):
            return p
    return None


FONT = _first_existing(FONT_CANDIDATES)
FONT_BOLD = _first_existing(FONT_BOLD_CANDIDATES) or FONT

# ---------------------------------------------------------------- 绘制指令
# 坐标是逻辑坐标，宽度固定 1000，高度随图内容定。PNG 后端按 scale 放大。


def rect(x, y, w, h, fill=None, stroke=None, r=0, sw=1):
    return {"t": "rect", "x": x, "y": y, "w": w, "h": h,
            "fill": fill, "stroke": stroke, "r": r, "sw": sw}


def line(x1, y1, x2, y2, stroke=LINE, sw=1, dash=None):
    return {"t": "line", "x1": x1, "y1": y1, "x2": x2, "y2": y2,
            "stroke": stroke, "sw": sw, "dash": dash}


def text(x, y, s, size=13, fill=TEXT, anchor="start", bold=False):
    return {"t": "text", "x": x, "y": y, "s": str(s), "size": size,
            "fill": fill, "anchor": anchor, "bold": bold}


def poly(pts, fill=None, stroke=None, sw=2):
    return {"t": "poly", "pts": pts, "fill": fill, "stroke": stroke, "sw": sw}


def spec(w, h, ops, bg=BG):
    return {"w": w, "h": h, "bg": bg, "ops": ops}


# ---------------------------------------------------------------- SVG 后端
def _esc(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def to_svg(s):
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
           'viewBox="0 0 %d %d" font-family="PingFang SC,Microsoft YaHei,sans-serif">'
           % (s["w"], s["h"], s["w"], s["h"])]
    out.append('<rect width="%d" height="%d" fill="%s"/>' % (s["w"], s["h"], s["bg"]))
    for o in s["ops"]:
        t = o["t"]
        if t == "rect":
            r = (' rx="%d"' % o["r"]) if o["r"] else ""
            st = (' stroke="%s" stroke-width="%s"' % (o["stroke"], o["sw"])) if o["stroke"] else ""
            fl = (' fill="%s"' % o["fill"]) if o["fill"] else ' fill="none"'
            out.append('<rect x="%s" y="%s" width="%s" height="%s"%s%s%s/>'
                       % (o["x"], o["y"], o["w"], o["h"], r, fl, st))
        elif t == "line":
            dash = (' stroke-dasharray="%s"' % ",".join(str(d) for d in o["dash"])) if o["dash"] else ""
            out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="%s"%s/>'
                       % (o["x1"], o["y1"], o["x2"], o["y2"], o["stroke"], o["sw"], dash))
        elif t == "text":
            weight = ' font-weight="700"' if o["bold"] else ""
            out.append('<text x="%s" y="%s" font-size="%s" fill="%s" text-anchor="%s" '
                       'dominant-baseline="central"%s>%s</text>'
                       % (o["x"], o["y"], o["size"], o["fill"], o["anchor"], weight, _esc(o["s"])))
        elif t == "poly":
            pts = " ".join("%s,%s" % (p[0], p[1]) for p in o["pts"])
            st = (' stroke="%s" stroke-width="%s"' % (o["stroke"], o["sw"])) if o["stroke"] else ""
            fl = (' fill="%s"' % o["fill"]) if o["fill"] else ' fill="none"'
            out.append('<polygon points="%s"%s%s/>' % (pts, fl, st))
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------- PNG 后端
_font_cache = {}


def _font(size, bold=False):
    key = (size, bold)
    if key not in _font_cache:
        from PIL import ImageFont
        path = FONT_BOLD if bold else FONT
        _font_cache[key] = ImageFont.truetype(path, size) if path else ImageFont.load_default()
    return _font_cache[key]


def _dashed(draw, x1, y1, x2, y2, fill, width, dash):
    """Pillow 没有虚线，自己按段切。"""
    import math
    dx, dy = x2 - x1, y2 - y1
    total = math.hypot(dx, dy)
    if total <= 0:
        return
    on, off = dash[0], dash[1] if len(dash) > 1 else dash[0]
    pos = 0.0
    while pos < total:
        e = min(pos + on, total)
        draw.line([(x1 + dx * pos / total, y1 + dy * pos / total),
                   (x1 + dx * e / total, y1 + dy * e / total)], fill=fill, width=width)
        pos = e + off


def to_png(s, scale=2):
    """返回 PNG 字节。scale=2 出二倍图，聊天窗口里不糊。"""
    from PIL import Image, ImageDraw
    W, H = int(s["w"] * scale), int(s["h"] * scale)
    img = Image.new("RGB", (W, H), s["bg"])
    d = ImageDraw.Draw(img)

    def S(v):
        return v * scale

    for o in s["ops"]:
        t = o["t"]
        if t == "rect":
            box = [S(o["x"]), S(o["y"]), S(o["x"] + o["w"]), S(o["y"] + o["h"])]
            if o["r"]:
                d.rounded_rectangle(box, radius=S(o["r"]), fill=o["fill"],
                                    outline=o["stroke"], width=max(1, int(S(o["sw"]))))
            else:
                d.rectangle(box, fill=o["fill"], outline=o["stroke"],
                            width=max(1, int(S(o["sw"]))))
        elif t == "line":
            a = (S(o["x1"]), S(o["y1"]))
            b = (S(o["x2"]), S(o["y2"]))
            if o["dash"]:
                _dashed(d, a[0], a[1], b[0], b[1], o["stroke"],
                        max(1, int(S(o["sw"]))), [S(x) for x in o["dash"]])
            else:
                d.line([a, b], fill=o["stroke"], width=max(1, int(S(o["sw"]))))
        elif t == "text":
            f = _font(max(8, int(S(o["size"]))), o["bold"])
            anchor = {"start": "lm", "middle": "mm", "end": "rm"}[o["anchor"]]
            d.text((S(o["x"]), S(o["y"])), o["s"], font=f, fill=o["fill"], anchor=anchor)
        elif t == "poly":
            pts = [(S(p[0]), S(p[1])) for p in o["pts"]]
            d.polygon(pts, fill=o["fill"], outline=o["stroke"],
                      width=max(1, int(S(o["sw"]))) if o["stroke"] else 0)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def render(s, fmt="svg", scale=2):
    """按格式出图，返回 (bytes, mime)。"""
    if fmt == "png":
        return to_png(s, scale=scale), "image/png"
    return to_svg(s).encode("utf-8"), "image/svg+xml"


def as_image_block(s, fmt="png", scale=2):
    """包成 MCP 的 image content 块。"""
    data, mime = render(s, fmt=fmt, scale=scale)
    return {"type": "image", "data": base64.b64encode(data).decode("ascii"), "mimeType": mime}


# ---------------------------------------------------------------- 图 1：RCCP
def rccp_spec(ratios, names=None, red_line=0.85, week_label="", title="RCCP 粗排：这一周瓶颈吃不吃得下"):
    """每台瓶颈机台本周负荷率，横条 + 红线。

    ratios 是 engine/rough.py 的返回值：{机台: 负荷率}。
    负荷率 = 该周落在机台上的工时 / 该周能力（5 个工作日 × 单班分钟）。
    """
    names = names or {}
    rows = list(ratios.items())
    rows.sort(key=lambda kv: -kv[1])

    W = 1000
    top = 96
    row_h = 52
    ax_y = top + row_h * len(rows) + 18
    H = ax_y + 56
    bar_x, bar_w = 250, 560
    scale_max = 1.2  # 横轴到 120%，超载也画得出来

    ops = []
    ops.append(text(40, 38, title, size=20, bold=True))
    ops.append(text(40, 66, week_label, size=13, fill=DIM))

    # 红线
    rx = bar_x + bar_w * (red_line / scale_max)
    ops.append(line(rx, top - 4, rx, top + row_h * len(rows) + 6, stroke=RED, sw=1.5, dash=[5, 4]))
    ops.append(text(rx, top - 16, "红线 %d%%" % round(red_line * 100), size=12, fill=RED, anchor="middle"))

    for i, (code, v) in enumerate(rows):
        y = top + i * row_h
        cy = y + row_h / 2
        nm = names.get(code) or code
        ops.append(text(40, cy - 8, "%s %s" % (code, nm), size=14, bold=True))
        ops.append(text(40, cy + 12, "%.1f%%" % (v * 100), size=13,
                        fill=RED if v > red_line else TEAL, bold=True))
        # 轨道
        ops.append(rect(bar_x, cy - 11, bar_w, 22, fill=SURFACE2, r=4))
        # 条
        w = max(3, bar_w * min(v, scale_max) / scale_max)
        color = RED if v > 1.0 else (AMBER if v > red_line else TEAL)
        ops.append(rect(bar_x, cy - 11, w, 22, fill=color, r=4))
        ops.append(text(bar_x + bar_w + 16, cy, "%.0f%%" % (v * 100), size=14, bold=True, fill=color))

    # 横轴刻度
    ops.append(line(bar_x, ax_y, bar_x + bar_w, ax_y, stroke=LINE, sw=1))
    for pct in (0, 25, 50, 75, 85, 100, 120):
        x = bar_x + bar_w * (pct / 100) / scale_max
        ops.append(text(x, ax_y + 14, "%d%%" % pct, size=11, fill=DIM, anchor="middle"))

    ops.append(text(40, H - 14, "负荷率 = 该周落在机台上的工时 ÷ 该周能力（5 工作日 × 480 分钟）；"
                                "红线 85% 来自排队论，不是拍脑袋", size=11, fill=DIM))
    return spec(W, H, ops)


# ---------------------------------------------------------------- 图 2：甘特
ORDER_COLORS = [AMBER, TEAL, BLUE, "#B98BE0", "#E08BB0", "#8BB9E0", "#D6C46A"]


def gantt_spec(machines, week_start=None, day_minutes=480, title="工序级有限产能排程（甘特）",
               subtitle=""):
    """每台机台一行，工序块按时间排开。换型段用深色标出来。

    machines 来自 engine/optimizer.py 的 opt['machines']：
    {机台: {'name': 中文名, 'jobs': [{order_id, start_abs, end_abs, setup_min, ...}]}}
    start_abs / end_abs 是从排程起点算起的分钟数。
    """
    import datetime

    codes = list(machines.keys())
    jobs_all = [j for c in codes for j in machines[c].get("jobs", [])]
    if not jobs_all:
        return spec(1000, 200, [text(40, 100, "这一周没有排上任何工序", size=16, fill=MUTED)])

    end_min = max(j["end_abs"] for j in jobs_all)
    days = max(1, int(-(-end_min // day_minutes)))

    W = 1000
    top = 134
    row_h = 46
    H = top + row_h * len(codes) + 74
    chart_x, chart_w = 150, 800
    px_per_min = chart_w / (days * day_minutes)

    order_ids = sorted({j["order_id"] for j in jobs_all})
    cmap = {oid: ORDER_COLORS[i % len(ORDER_COLORS)] for i, oid in enumerate(order_ids)}

    ops = []
    ops.append(text(40, 38, title, size=20, bold=True))
    ops.append(text(40, 66, subtitle, size=13, fill=DIM))

    # 日期竖线 + 标签
    base = week_start
    for d in range(days):
        x = chart_x + d * day_minutes * px_per_min
        ops.append(line(x, top - 22, x, top + row_h * len(codes), stroke=LINE_SOFT, sw=1))
        lab = ""
        if base is not None:
            lab = (base + datetime.timedelta(days=d)).strftime("%m-%d")
        ops.append(text(x + 6, top - 32, lab or ("第 %d 天" % (d + 1)), size=11, fill=DIM))
    ops.append(line(chart_x + days * day_minutes * px_per_min, top - 22,
                    chart_x + days * day_minutes * px_per_min, top + row_h * len(codes),
                    stroke=LINE_SOFT, sw=1))

    # 每台机台一行
    for i, code in enumerate(codes):
        y = top + i * row_h
        nm = machines[code].get("name") or code
        ops.append(text(40, y + row_h / 2 - 7, code, size=14, bold=True))
        ops.append(text(40, y + row_h / 2 + 11, nm, size=11, fill=DIM))
        ops.append(rect(chart_x, y + 6, chart_w, row_h - 12, fill=SURFACE, r=3))

        for j in machines[code].get("jobs", []):
            x0 = chart_x + j["start_abs"] * px_per_min
            x1 = chart_x + j["end_abs"] * px_per_min
            w = max(2, x1 - x0)
            col = cmap[j["order_id"]]
            setup = j.get("setup_min", 0) or 0
            # 换型段：深色压在上面
            if setup:
                sw_ = setup * px_per_min
                ops.append(rect(x0, y + 8, max(2, sw_), row_h - 16, fill=AMBER_DEEP, r=2))
                x0b = x0 + sw_
            else:
                x0b = x0
            ops.append(rect(x0b, y + 8, max(2, x1 - x0b), row_h - 16, fill=col, r=2))
            # 够宽才写字
            if w > 46:
                short = j["order_id"][-4:]
                ops.append(text((x0 + x1) / 2, y + row_h / 2, short, size=10, fill="#06121E",
                                anchor="middle", bold=True))

    # 图例：订单
    lg_y = top + row_h * len(codes) + 20
    ops.append(text(40, lg_y + 10, "订单", size=11, fill=DIM))
    lx = 82
    for oid in order_ids:
        ops.append(rect(lx, lg_y + 2, 12, 12, fill=cmap[oid], r=2))
        ops.append(text(lx + 18, lg_y + 9, oid[-6:], size=11, fill=MUTED))
        lx += 82
    ops.append(rect(lx, lg_y + 2, 12, 12, fill=AMBER_DEEP, r=2))
    ops.append(text(lx + 18, lg_y + 9, "换型", size=11, fill=MUTED))

    ops.append(text(40, H - 22, "同一套 engine/optimizer.py：工序级有限产能 + 模拟退火，"
                                "换型按楞型/印版/模具判定", size=11, fill=DIM))
    return spec(W, H, ops)


# ---------------------------------------------------------------- 图 3：全过程
def flow_spec(steps, question="", intent_label="", total_ms=0, title="Agent 全过程：从一句话到一张答复单"):
    """横向时间线：意图 → 逐个工具调用 → 汇总。

    steps 来自 /api/agent/run 的 steps：每条有 tool / why / ok / ms / mode / summary。
    这张图画的是"它到底做了哪几步、每步花了多久"，不是示意图。
    """
    n = len(steps)
    node_w = 210 if n <= 5 else 178
    gap = 46
    top = 150
    node_h = 116
    H = top + node_h + 110

    # 画布宽度必须按最后一个节点算出来，不能拍一个固定值：
    # 否则步骤一多，「答复单」会被画到画布外面裁掉。
    node_start = 40 + gap + 96 + gap
    end_x = node_start + n * node_w + (n - 1) * gap if n else node_start
    answer_x = end_x + gap
    W = max(1000, answer_x + 112 + 40)

    ops = []
    ops.append(text(40, 40, title, size=20, bold=True))
    q = question if len(question) <= 46 else question[:44] + "…"
    ops.append(text(40, 68, "问：" + q, size=13, fill=MUTED))
    ops.append(text(40, 92, "识别意图：%s　·　共 %d 次工具调用　·　总耗时 %s 毫秒"
                    % (intent_label or "-", n, ("%.0f" % total_ms) if total_ms else "?"),
                    size=13, fill=DIM))

    # 起点：意图
    x0 = 40 + gap
    ops.append(rect(x0, top + 22, 96, 72, fill=SURFACE2, stroke=LINE, r=10))
    ops.append(text(x0 + 48, top + 48, "意图", size=13, fill=DIM, anchor="middle"))
    ops.append(text(x0 + 48, top + 70, "识别", size=14, bold=True, anchor="middle"))

    x = x0 + 96
    for i, st in enumerate(steps):
        ok = st.get("ok")
        color = TEAL if ok else RED
        bx = x + gap
        by = top
        # 连线
        ops.append(line(x, top + 58, bx, top + 58, stroke=LINE, sw=1.5))
        # 箭头
        ops.append(poly([(bx - 7, top + 53), (bx, top + 58), (bx - 7, top + 63)], fill=LINE))
        # 节点
        ops.append(rect(bx, by, node_w, node_h, fill=SURFACE, stroke=LINE, r=10))
        ops.append(rect(bx, by, 3, node_h, fill=color, r=1))
        ops.append(text(bx + 16, by + 24, st.get("tool", "?"), size=14, bold=True))
        mode = st.get("mode") or st.get("transport") or ""
        ms = st.get("ms")
        sub = ("%s%s" % (mode, ("　%.0fms" % ms) if ms else "")).strip()
        ops.append(text(bx + 16, by + 46, sub, size=11, fill=DIM))
        why = st.get("why") or ""
        if len(why) > 18:
            why = why[:17] + "…"
        ops.append(text(bx + 16, by + 72, why, size=12, fill=MUTED))
        ops.append(text(bx + 16, by + 96, "成功" if ok else ("失败：" + (st.get("error") or "")[:10]),
                        size=12, fill=color, bold=True))
        x = bx + node_w

    # 终点：答复单
    ex = answer_x
    ops.append(line(x, top + 58, ex, top + 58, stroke=LINE, sw=1.5))
    ops.append(poly([(ex - 7, top + 53), (ex, top + 58), (ex - 7, top + 63)], fill=LINE))
    ops.append(rect(ex, top + 22, 112, 72, fill=AMBER, r=10))
    ops.append(text(ex + 56, top + 48, "答复单", size=14, bold=True, fill="#06121E", anchor="middle"))
    ops.append(text(ex + 56, top + 70, "三档交期", size=12, fill="#06121E", anchor="middle"))

    ops.append(text(40, H - 30, "每一步都是真的工具调用，不是示意图；"
                                "灰底是工具名，右侧数字是本次实际耗时（毫秒）", size=11, fill=DIM))
    return spec(W, H, ops)


# ---------------------------------------------------------------- 对外入口
def insert_spec(result, title="插单三方案：挤谁、花多少、怎么选"):
    """插单代价对比：两个目标分开画，再把「挤到了谁」逐单列出来。

    result 是 engine/scenarios.py evaluate() 的返回值：
      insert / scenarios[{code,name,slip_days,cost,dominated,reason,details.affected}]
      / pareto_front / recommended / cost_model

    为什么分三段：推迟天数和钱单位不同，塞进同一根横轴会误导；
    而这张图真正要回答的是「挤到了谁」，所以受影响订单必须逐单列出来，
    只给一个总数等于没说。
    """
    ins = result.get('insert') or {}
    rows = list(result.get('scenarios') or [])
    front = set(result.get('pareto_front') or [])
    rec = (result.get('recommended') or {}).get('code')
    GREY = "#7A828F"

    W = 1000
    left, name_w = 40, 290
    bar_x = left + name_w
    bar_w = 430
    row_h = 48

    ops = [text(left, 38, title, size=20, bold=True)]
    ops.append(text(left, 66, "插单 %s 只 · 要求交期 %s · 代价是三次真排程算出来的，不是估的"
                    % (ins.get('qty'), ins.get('due')), size=13, fill=DIM))

    def section(y, label):
        ops.append(text(left, y, label, size=14, bold=True))
        return y + 12

    # ---- 段 1：推迟天数 ----
    y = section(100, "受影响订单总推迟天数（加权：已确认单 ×2）")
    max_v = max([float(s.get('slip_days') or 0) for s in rows] + [1.0])
    for s in rows:
        y += row_h
        cy = y + 14
        code = s.get('code')
        on = code in front
        col = TEAL if on else GREY
        ops.append(text(left, cy - 4, "%s %s" % (code, s.get('name') or ''), size=13, bold=on))
        tag = "前沿" if on else "被支配"
        if code == rec:
            tag += " · 推荐"
        ops.append(text(left, cy + 14, tag, size=11, fill=col))
        ops.append(rect(bar_x, cy - 9, bar_w, 18, fill=SURFACE2, r=4))
        v = float(s.get('slip_days') or 0)
        ops.append(rect(bar_x, cy - 9, max(3.0, bar_w * v / max_v) if v else 3.0, 18, fill=col, r=4))
        ops.append(text(bar_x + bar_w + 14, cy, "%.1f 天" % v, size=13, bold=True, fill=col))

    # ---- 段 2：额外成本 ----
    y = section(y + 34, "额外成本（元）：加班费 + 违约赔付 + 插单晚交的关系成本 + 拒单丢的毛利")
    max_c = max([float(s.get('cost') or 0) for s in rows] + [1.0])
    for s in rows:
        y += row_h
        cy = y + 14
        code = s.get('code')
        on = code in front
        col = TEAL if on else GREY
        ops.append(text(left, cy, "%s %s" % (code, s.get('name') or ''), size=13, bold=on))
        ops.append(rect(bar_x, cy - 9, bar_w, 18, fill=SURFACE2, r=4))
        c = float(s.get('cost') or 0)
        ops.append(rect(bar_x, cy - 9, max(3.0, bar_w * c / max_c) if c else 3.0, 18, fill=col, r=4))
        ops.append(text(bar_x + bar_w + 14, cy, "%s 元" % format(int(round(c)), ","),
                        size=13, bold=True, fill=col))

    # ---- 段 3：受影响订单明细 ----
    y = section(y + 34, "挤到了谁：受影响的在制订单逐单列出（按推迟天数从长到短）")
    any_aff = False
    for s in rows:
        aff = sorted(((s.get('details') or {}).get('affected') or []),
                     key=lambda a: -int(a.get('slip_days') or 0))
        if not aff:
            continue
        any_aff = True
        code = s.get('code')
        col = TEAL if code in front else GREY
        y += 28
        ops.append(text(left, y, "方案 %s：%d 单让位" % (code, len(aff)), size=13, bold=True, fill=col))
        for a in aff[:8]:
            y += 30
            cy = y + 8
            ops.append(text(left + 16, cy, a.get('order_id') or '', size=12))
            ops.append(text(left + 132, cy, "%s → %s" % (a.get('old'), a.get('new')), size=12, fill=DIM))
            ops.append(text(left + 262, cy, "已确认" if a.get('confirmed') else "询单",
                            size=11, fill=RED if a.get('confirmed') else DIM))
            ops.append(rect(left + 330, cy - 7, 20, 14, fill=col, r=2))
            ops.append(text(left + 360, cy, "推迟 %d 天" % int(a.get('slip_days') or 0),
                            size=12, bold=True, fill=col))
        if len(aff) > 8:
            y += 24
            ops.append(text(left + 16, y, "（还有 %d 单未列出）" % (len(aff) - 8), size=11, fill=DIM))

    if not any_aff:
        y += 32
        ops.append(text(left, y, "这次插单没挤掉任何在制订单——本周还有富余产能。",
                        size=14, bold=True, fill=TEAL))
        y += 24
        ops.append(text(left, y, "所以 A/B 的代价都是 0，只有拒单在丢毛利。"
                                 "想看到取舍：把交期收紧，或者把数量加大。", size=12, fill=DIM))

    cm = result.get('cost_model') or {}
    y += 46
    ops.append(text(left, y, "成本口径：加班 %.0f 元/分钟 · 已确认单违约 %.0f 元/天 · "
                             "单只毛利 %.2f 元 · 插单晚交关系成本 %.0f 元/天（可按工厂财务口径改 CostModel）"
                    % (cm.get('overtime_per_min') or 0, cm.get('penalty_per_day') or 0,
                       cm.get('margin_per_unit') or 0, cm.get('goodwill_per_day') or 0),
                    size=11, fill=DIM))
    return spec(W, y + 34, ops)


def chart_for_insert(result):
    return insert_spec(result)


def chart_for_rccp(ratios, names=None, week_label="", red_line=0.85):
    return rccp_spec(ratios, names=names, week_label=week_label, red_line=red_line)


def chart_for_gantt(machines, week_start=None, day_minutes=480, subtitle=""):
    return gantt_spec(machines, week_start=week_start, day_minutes=day_minutes, subtitle=subtitle)


def chart_for_flow(steps, question="", intent_label="", total_ms=0):
    return flow_spec(steps, question=question, intent_label=intent_label, total_ms=total_ms)
