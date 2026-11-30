# -*- coding: utf-8 -*-
"""把排程结果渲染成自包含 HTML（交期答复单 + 瓶颈甘特图）。"""
from datetime import date
from typing import Dict, List

from .model import Order, Resource, PromiseCard, business_days

CSS = """
:root{--red:#C00000;--blue:#2F5597;--ink:#1A1A1A;--gray:#595959;--line:#E5E5E5;
--lblue:#EAF0F9;--lred:#FDECEC;--lorange:#FBE5D6;--lgreen:#E2EFDA}
*{box-sizing:border-box}body{margin:0;background:#F7F8FA;color:var(--ink);
font-family:"Microsoft YaHei","PingFang SC","Noto Sans CJK SC",system-ui,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:28px 26px 40px}
h1{font-size:24px;margin:0 0 4px;color:var(--red)}.sub{color:var(--gray);font-size:13px;margin-bottom:22px}
.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:18px}
.card{background:#fff;border:1px solid var(--line);border-radius:10px;padding:16px 18px}
.card .k{font-size:12px;color:var(--gray)}.card .v{font-size:26px;font-weight:700;margin:4px 0}
.card .n{font-size:12px;color:var(--gray)}
.c-green{color:#548235}.c-blue{color:var(--blue)}.c-red{color:var(--red)}
.bar{height:10px;background:#EEE;border-radius:6px;overflow:hidden;margin:10px 0 4px}
.bar i{display:block;height:100%;background:#548235}
.two{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:16px 0 22px}
.box{background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px 18px}
.box h3{margin:0 0 10px;font-size:14px;color:var(--blue)}
.box.warn h3{color:var(--red)}
.box ul{margin:0;padding-left:18px;line-height:1.9;font-size:13px}
.gantt{background:#fff;border:1px solid var(--line);border-radius:10px;padding:18px}
.ghead{display:flex;align-items:center;gap:14px;margin-bottom:12px;font-size:12px;color:var(--gray)}
.dot{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;vertical-align:-1px}
.grid{display:grid;grid-template-columns:90px 1fr;gap:0}
.days{display:grid;grid-template-columns:repeat(5,1fr);font-size:12px;color:var(--gray);
text-align:center;border-bottom:1px solid var(--line);padding-bottom:6px;margin-bottom:6px}
.row{display:contents}
.rname{font-size:13px;font-weight:700;padding-top:18px}
.track{position:relative;height:88px;border-bottom:1px dashed var(--line)}
.track .lane{position:absolute;left:0;right:0;top:0;bottom:0;
background:repeating-linear-gradient(to right,transparent 0,transparent calc(20% - 1px),#F1F1F1 calc(20% - 1px),#F1F1F1 20%)}
.b{position:absolute;height:30px;border-radius:5px;font-size:11px;line-height:30px;
padding:0 7px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:#fff}
.conf{background:#9DB7DD}.new{background:#C00000}.chg{background:#D9D9D9;color:#555}
.slot{position:absolute;height:30px;border:1px dashed #C55A11;background:#FBE5D6;color:#C55A11;
border-radius:5px;font-size:11px;line-height:30px;text-align:center}
.foot{margin-top:18px;font-size:12px;color:var(--gray);line-height:1.8}
.tag{display:inline-block;background:var(--lred);color:var(--red);border-radius:4px;
padding:2px 8px;font-size:12px;margin-right:6px}
"""

def _pct(minutes: int, cap: int) -> float:
    return max(0.0, min(100.0, minutes / cap * 100))

def render(card: PromiseCard, order: Order, resources: Dict[str, Resource],
           day_usage: Dict[str, List[dict]], week_start: date, out_path: str) -> None:
    days = business_days(week_start, 5)
    cap = {k: int(v.daily_minutes * 0.92) for k, v in resources.items() if v.bottleneck}

    rows_html = []
    for code, res in resources.items():
        if not res.bottleneck or not day_usage.get(code):
            continue
        bars = []
        # 按天分泳道
        per_day: Dict[date, List[dict]] = {d: [] for d in days}
        for u in day_usage.get(code, []):
            if u["day"]:
                per_day[u["day"]].append(u)
        for di, d in enumerate(days):
            lane = 0
            for u in sorted(per_day[d], key=lambda x: x["start_min"]):
                left = di * 20 + _pct(u["start_min"], cap[code]) * 0.2
                width = max(1.2, _pct(u["minutes"], cap[code]) * 0.2)
                cls = "new" if u["status"] == "new" else "conf"
                label = f'{u["order_id"]} · {u["minutes"]}min'
                bars.append(f'<div class="b {cls}" style="left:{left:.2f}%;width:{width:.2f}%;top:{8+lane*34}px" title="{label}">{label}</div>')
                lane += 1
            # 插单槽
            used = sum(x["minutes"] + x["change"] for x in per_day[d])
            if used < cap[code]:
                left = di * 20 + _pct(used, cap[code]) * 0.2
                width = max(0.8, _pct(cap[code] - used, cap[code]) * 0.2)
                bars.append(f'<div class="slot" style="left:{left:.2f}%;width:{width:.2f}%;top:{8+max(lane,1)*34}px">插单槽</div>')
        rows_html.append(
            f'<div class="rname">{res.name}<div style="font-size:11px;color:#8C8C8C;font-weight:400">{code}</div></div>'
            f'<div class="track"><div class="lane"></div>{"".join(bars)}</div>')

    days_html = "".join(f"<div>{d:%m/%d} 周{'一二三四五'[d.weekday()]}</div>" for d in days)
    cond = "".join(f"<li>{c}</li>" for c in card.conditions)
    trig = "".join(f"<li>{t}</li>" for t in card.triggers)
    risks = "".join(f"<li>{r}</li>" for r in (card.risks or ["无重大风险"]))
    pct = int(card.confidence * 100)

    html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>交付链 · 交期答复单 {card.order_id}</title><style>{CSS}</style></head>
<body><div class="wrap">
<h1>交期答复单 · {card.order_id}</h1>
<div class="sub">{order.customer} ｜ {order.product} ｜ {order.flute} 楞 ｜ {order.qty:,} 只 ｜ 客户要求 {order.due:%m/%d}
 ｜ <span class="tag">版本 V1</span></div>

<div class="cards">
  <div class="card"><div class="k">最早</div><div class="v c-green">{card.earliest:%m月%d日}</div><div class="n">材料齐、插单槽可用</div></div>
  <div class="card"><div class="k">最可能</div><div class="v c-blue">{card.likely:%m月%d日}</div><div class="n">对外正式答复（P50）</div></div>
  <div class="card"><div class="k">最晚</div><div class="v c-red">{card.latest:%m月%d日}</div><div class="n">含主要风险（P90）</div></div>
</div>

<div class="box"><div style="font-size:13px;font-weight:700">把握度 <span class="c-green">{pct}%</span></div>
  <div class="bar"><i style="width:{pct}%"></i></div>
  <div style="font-size:12px;color:#595959">按 {card.likely:%m/%d} 答复；风险项越多，把握度越低。</div>
</div>

<div class="two">
  <div class="box"><h3>前提条件（不满足则重算）</h3><ul>{cond}</ul></div>
  <div class="box warn"><h3>触发重排的条件</h3><ul>{trig}</ul></div>
</div>

<div class="box warn" style="margin-bottom:18px"><h3>风险项（{len(card.risks)}）</h3><ul>{risks}</ul></div>

<div class="gantt">
  <div class="ghead"><b style="color:#1A1A1A;font-size:14px">瓶颈资源排程</b>
    <span><i class="dot" style="background:#9DB7DD"></i>已确认</span>
    <span><i class="dot" style="background:#C00000"></i>新版答复</span>
    <span><i class="dot" style="background:#FBE5D6;border:1px dashed #C55A11"></i>插单槽</span>
    <span style="margin-left:auto">每天预留 8% 产能</span>
  </div>
  <div class="grid"><div></div><div class="days">{days_html}</div>{''.join(rows_html)}</div>
</div>

<div class="foot">本页由原型自动生成：粗排给窗口，细排锁日子，交期答复单把日子变成带前提的答复。<br>
数据为演示用模拟数据，不含任何真实客户信息。｜ 交付链队 ｜ Apache-2.0</div>
</div></body></html>"""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
