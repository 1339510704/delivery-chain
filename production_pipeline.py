# -*- coding: utf-8 -*-
"""正确的业务链路：销售订单只做 ATP 承诺；排产对象是生产订单/计划订单。

用户指正（2026-12-20）：交期答复可以对销售订单做 ATP 承诺，但交期答复排产
必须针对净需求/计划订单/生产订单。之前 sap_pipeline 直接拿销售订单排产是错的。

本模块从 300 测试机读真实生产订单（AFKO+AFPO）和计划订单（PLAF），
把它们映射成 engine.Order，跑真·模拟退火排程，产出三档交期。

数据来源（SAP 300 测试机实测字段）：
  - 生产订单：AFKO(aufnr/gamng/gstrp/gltrp) + AFPO(aufnr/matnr/psmng/dgltp)
  - 计划订单：PLAF(plnum/matnr/gsmng)
  - 净需求：MDRS(matnr/bdter/plnum)
只读取数，不写回 SAP。
"""
from __future__ import annotations

import sys, re
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from sap_pipeline import _run_sql, strip_zeros
from engine import model as M
from engine import rough, fine, optimizer, promise

DATA = ROOT / 'data'
WEEK_START = date(2026, 11, 16)  # 演示排程基准周


def fetch_material_texts(matnrs, lang='1'):
    """批量取物料描述：一次 MAKT IN 查询，避免逐条查太慢。

    lang='1' 是中文。SAP 主数据可能没维护某种语言，取不到就返回空串。
    """
    codes = sorted({m for m in matnrs if m})
    if not codes:
        return {}
    ids = ','.join("'" + m + "'" for m in codes)
    try:
        rows = _run_sql(
            f"SELECT matnr, maktx FROM makt WHERE matnr IN ({ids}) AND spras = '{lang}'",
            rows=max(50, len(codes) * 2))
    except Exception:
        return {}
    return {strip_zeros(r['MATNR']): (r.get('MAKTX') or '').strip() for r in rows}


def fetch_production_orders(limit=10):
    """拉真实生产订单：AFKO 抬头 + AFPO 行项目，按订单号 IN 关联（2 次查询）。"""
    heads = _run_sql('SELECT aufnr, gamng, gstrp, gltrp FROM afko', rows=limit)
    if not heads:
        return []
    ids = ','.join("'" + h['AUFNR'] + "'" for h in heads)
    items = _run_sql(
        f'SELECT aufnr, matnr, psmng, dgltp, meins FROM afpo WHERE aufnr IN ({ids})',
        rows=max(50, limit * 2))
    by_so = {}
    for it in items:
        by_so.setdefault(it['AUFNR'], []).append(it)
    out = []
    for h in heads:
        lines = by_so.get(h['AUFNR'], [])
        if not lines:
            continue
        it = lines[0]
        try:
            qty = int(float(it.get('PSMNG') or h.get('GAMNG') or 0))
        except Exception:
            qty = 0
        out.append({
            'order_no': h['AUFNR'],
            'material': it['MATNR'],
            'material_no': strip_zeros(it['MATNR']),
            'qty': qty,
            'unit': it.get('MEINS', ''),
            'start_date': h.get('GSTRP', ''),
            'finish_date': h.get('GLTRP', ''),
            'doc_date': it.get('DGLTP', ''),
            'order_type': '生产订单',
        })
    texts = fetch_material_texts([o['material'] for o in out])
    for o in out:
        o['material_desc'] = texts.get(o['material_no'], '')
    return out


def fetch_planned_orders(limit=10):
    """拉真实计划订单：PLAF(plnum/matnr/gsmng)。数量字段 gsmng=总数量。"""
    rows = _run_sql('SELECT plnum, matnr, gsmng FROM plaf', rows=limit)
    out = []
    for r in rows:
        try:
            qty = int(float(r.get('GSMNG') or 0))
        except Exception:
            qty = 0
        out.append({
            'order_no': r['PLNUM'],
            'material': r['MATNR'],
            'material_no': strip_zeros(r['MATNR']),
            'qty': qty,
            'start_date': '',
            'finish_date': '',
            'doc_date': '',
            'order_type': '计划订单',
        })
    texts = fetch_material_texts([o['material'] for o in out])
    for o in out:
        o['material_desc'] = texts.get(o['material_no'], '')
    return out


def fetch_net_requirements(limit=10):
    """拉真实净需求：MDRS(matnr/bdter/plnum)。bdter=需求日期。"""
    rows = _run_sql('SELECT matnr, bdter, plnum FROM mdrs', rows=limit)
    out = []
    for r in rows:
        d = (r.get('BDTER') or '').strip()
        if not re.match(r'^\d{8}$', d):
            continue  # 部分行 bdter 不是日期（脏数据），跳过
        out.append({
            'order_no': r.get('PLNUM') or '(无计划号)',
            'material': r['MATNR'],
            'material_no': strip_zeros(r['MATNR']),
            'qty': 0,  # MDRS 数量字段本机不可读，标 0
            'start_date': d,
            'finish_date': d,
            'doc_date': d,
            'order_type': '净需求',
        })
    texts = fetch_material_texts([o['material'] for o in out])
    for o in out:
        o['material_desc'] = texts.get(o['material_no'], '')
    return out


def production_to_domain(p, week_start=WEEK_START):
    """生产订单 → engine.Order。SAP 没有的工艺字段按物料推断并标注。"""
    mat = p.get('material', '')
    # 门幅优先从物料描述里找（描述里常写 "665*1075" 或 "1300mm"），找不到再用物料号
    desc = p.get('material_desc') or ''
    m = re.search(r'(\d{3,4})\s*mm', desc) or re.search(r'(\d{4})\s*mm', mat)
    unfold = int(m.group(1)) if m else 2000
    return M.Order(
        id=p['order_no'], customer='(内部生产订单)', product=mat,
        print_type='water', project_no='10', qty=max(1, int(p.get('qty') or 1)),
        ups=2, unfold_mm=unfold, flute='C' if 'C楞' in mat else 'B',
        material='按物料号推断' if not m else f'{unfold}mm 展开',
        colors=3, due=week_start + timedelta(days=5), priority=3, status='new',
        material_eta=week_start,
    )


def schedule_production(p, week_start=WEEK_START, iters=300):
    """对生产订单/计划订单/净需求跑真排程，产出三档交期。"""
    orders = M.load_orders(str(DATA / 'orders.csv'))
    resources = M.load_resources(str(DATA / 'resources.csv'))
    routing = M.load_routing(str(DATA / 'routing.csv'))

    target = production_to_domain(p, week_start)
    pool = orders + [target]
    ops = M.build_ops(pool, routing)

    window, ratios = rough.feasible_window(target, pool, ops, resources, week_start)
    opt = optimizer.optimize(pool, ops, resources, week_start,
                             horizon_days=10, iters=iters, routing=routing)

    entries = []
    for rec in opt.get('schedule', opt.get('entries', [])):
        if str(rec.get('order_id')) == target.id:
            entries.append(M.ScheduleEntry(
                order_id=target.id, resource=rec.get('resource', ''),
                start=rec.get('start'), end=rec.get('end')))
    if not entries:
        entries, _ = fine.schedule_bottlenecks(pool, ops, resources, week_start)
        entries = [e for e in entries if e.order_id == target.id]

    # RSI 经验回写：把人工审批生效的规则文本喂给答复引擎，影响把握度
    try:
        import rsi
        active_rules = rsi.active_rule_texts()
    except Exception:
        active_rules = []
    card = promise.build_promise(target, entries, ops, week_start,
                                 active_rules=active_rules)
    origin = {
        'order_no': f"SAP {p['order_type']}号（真实，AFKO-AUFNR/PLAF-PLNUM）",
        'material': 'SAP 物料号（真实，AFPO-MATNR/PLAF-MATNR）',
        'qty': 'SAP 数量（真实，AFPO-PSMNG/PLAF-GSMNG）',
        'start_date': 'SAP 计划开始（真实，AFKO-GSTRP）' if p.get('start_date') else 'SAP 无此字段',
        'finish_date': 'SAP 计划完工（真实，AFKO-GLTRP）' if p.get('finish_date') else 'SAP 无此字段',
        '楞型/门幅/拼版': 'SAP 无此字段，按物料号推断（inferred，非真实）',
    }
    return {
        'source': 'SAP_REAL_PRODUCTION',
        'order_type': p['order_type'],
        'production_order': p,
        'field_origin': origin,
        'promise': card.to_dict(),
        'feasible_window': window.isoformat() if window else None,
        'load_ratios': {k: round(v, 3) for k, v in ratios.items()},
        'algorithm': '工序级有限产能 + 模拟退火（engine/optimizer.py，真算法）',
        'rsi_rules_applied': active_rules,
        'note': '排产针对生产订单/计划订单，不是销售订单；销售订单仅做ATP承诺。交期基准用演示周。',
    }


if __name__ == '__main__':
    import json
    print('=== 生产订单 ===')
    print(json.dumps(fetch_production_orders(5), ensure_ascii=False, indent=2))
    print('=== 计划订单 ===')
    print(json.dumps(fetch_planned_orders(5), ensure_ascii=False, indent=2))
    print('=== 净需求 ===')
    print(json.dumps(fetch_net_requirements(5), ensure_ascii=False, indent=2))
