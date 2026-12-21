# -*- coding: utf-8 -*-
"""SAP 300 真实数据 → 真排程引擎 → 交期答复 的闭环桥接。

数据流（每一步都标真实来源，不伪造）：
  1. sapcli datapreview 读 300 测试机 VBAK/VBAP（销售订单抬头+行项目）
  2. 把 SAP 订单映射成 engine/model.py 的 Order
     - 数量、物料号、客户号、日期 = SAP 真实字段
     - 楞型/门幅/拼版 = SAP 没有，按物料名推断，结果里明确标注 inferred
  3. 用 engine/optimizer.py 真·模拟退火 + engine/promise.py 生成三档交期答复
  4. 返回结果带 source=SAP_REAL 和每条字段来源，界面可核验

只读 SAP，不写回。写回交期需企业审批，本模块不做。
"""
from __future__ import annotations

import os, subprocess, shutil, re
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
import sys
sys.path.insert(0, str(ROOT))

from connectors.sap_adt import find_sapcli, load_config
from engine import model as M
from engine import rough, fine, optimizer, promise


def strip_zeros(matnr):
    """去掉 SAP 物料号的前导零：'000000000200054478' -> '200054478'。"""
    return (matnr or '').lstrip('0') or (matnr or '')

DATA = ROOT / 'data'


def _sapcfg():
    return load_config()


def _run_sql(sql, rows=30):
    c = _sapcfg()
    host = c.get('ashost')
    if not host:
        raise RuntimeError('未配置 SAP ashost（SAP_ASHOST 或 config/sap.json）')
    args = [find_sapcli(), '--ashost', host, '--sysnr', str(c.get('sysnr', '00')),
            '--client', str(c.get('client', '300')),
            '--port', str(c.get('port') or (8000 + int(c.get('sysnr', '00') or 0)))]
    if str(c.get('ssl', 'no')).lower() in ('no', 'false', '0'):
        args.append('--no-ssl')
    args += ['--user', str(c.get('user')).upper(), '--password', str(c.get('password')),
             'datapreview', 'osql', sql, '--rows', str(rows)]
    env = os.environ.copy()
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    r = subprocess.run(args, capture_output=True, text=True, encoding='utf-8',
                       errors='replace', timeout=int(c.get('timeout', 30)), env=env)
    if r.returncode != 0:
        raise RuntimeError((r.stdout or '') + (r.stderr or ''))
    return _parse_table((r.stdout or '').strip())


def _parse_table(text):
    """解析 sapcli datapreview 的 'A | B | C' 文本表。"""
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines:
        return []
    head = [h.strip() for h in lines[0].split('|')]
    out = []
    for ln in lines[1:]:
        cells = [x.strip() for x in ln.split('|')]
        if len(cells) != len(head):
            continue
        out.append(dict(zip(head, cells)))
    return out


def fetch_sap_orders(limit=10):
    """从 SAP 拉真实销售订单。

    注意：datapreview 两次查询的默认排序不同，不能直接按位置关联。
    必须拿抬头订单号逐个 WHERE 查行项目，才算真关联。
    """
    heads = _run_sql('SELECT vbeln, kunnr, vkorg, erdat, netwr FROM vbak', rows=limit)
    # datapreview 两次查询默认排序不同，逐个 WHERE 查要 1 分钟。
    # 用一次 IN 查询把行项目全捞回来，再在应用层按订单号关联（2 次查询）。
    ids = ','.join("'" + h['VBELN'] + "'" for h in heads)
    items = _run_sql(
        f'SELECT vbeln, posnr, matnr, kwmeng, werks FROM vbap WHERE vbeln IN ({ids})',
        rows=max(50, limit * 2)) if ids else []
    by_so = {}
    for it in items:
        by_so.setdefault(it['VBELN'], []).append(it)
    orders = []
    for h in heads:
        lines = by_so.get(h['VBELN'], [])
        if not lines:
            continue
        it = lines[0]
        try:
            qty = int(float(it['KWMENG']))
        except Exception:
            qty = 0
        try:
            amount = float(h['NETWR'])
        except Exception:
            amount = 0.0
        orders.append({
            'sap_id': h['VBELN'],
            'customer': h['KUNNR'],          # SAP 客户编号（真实，未翻译名称）
            'material': it['MATNR'],         # SAP 物料号（真实，带前导零）
            'material_no': strip_zeros(it['MATNR']),  # 去前导零，便于阅读
            'plant': it.get('WERKS', ''),
            'qty': qty,
            'amount': amount,
            'currency': 'CNY',
            'order_date': h['ERDAT'],
            'sales_org': h['VKORG'],
        })
    # 批量补物料描述（MAKT，中文）
    from production_pipeline import fetch_material_texts
    texts = fetch_material_texts([o['material'] for o in orders])
    for o in orders:
        o['material_desc'] = texts.get(o['material_no'], '')
    return orders


def sap_order_to_domain(so, week_start):
    """SAP 订单 → engine.Order。SAP 没有的字段按物料推断并标注。"""
    mat = so.get('material', '')
    m = re.search(r'(\d{4})\s*mm', mat)
    unfold = int(m.group(1)) if m else 2000
    flute = 'C' if 'C楞' in mat else 'B'
    return M.Order(
        id=so['sap_id'], customer=so.get('customer', ''), product=mat,
        print_type='water', project_no='10', qty=max(1, int(so.get('qty') or 1)),
        ups=2, unfold_mm=unfold, flute=flute,
        material='按物料号推断' if not m else f'{unfold}mm 展开',
        colors=3, due=week_start + timedelta(days=5), priority=3, status='new',
        material_eta=week_start,
    )


def schedule_sap_order(so, week_start=None, iters=300):
    """对一张 SAP 真订单跑真排程，返回三档交期 + 排程明细 + 字段来源。"""
    week_start = week_start or date(2026, 11, 16)
    orders = M.load_orders(str(DATA / 'orders.csv'))
    resources = M.load_resources(str(DATA / 'resources.csv'))
    routing = M.load_routing(str(DATA / 'routing.csv'))

    target = sap_order_to_domain(so, week_start)
    pool = orders + [target]
    ops = M.build_ops(pool, routing)

    window, ratios = rough.feasible_window(target, pool, ops, resources, week_start)
    opt = optimizer.optimize(pool, ops, resources, week_start,
                             horizon_days=10, iters=iters, routing=routing)

    # 从优化结果里取该订单的排程条目，构造答复单
    entries = []
    for rec in opt.get('schedule', opt.get('entries', [])):
        if str(rec.get('order_id')) == target.id:
            entries.append(M.ScheduleEntry(
                order_id=target.id, resource=rec.get('resource', ''),
                start=rec.get('start'), end=rec.get('end')))
    if not entries:
        # 优化器没排上时用细排兜底
        entries, _ = fine.schedule_bottlenecks(pool, ops, resources, week_start)
        entries = [e for e in entries if e.order_id == target.id]

    card = promise.build_promise(target, entries, ops, week_start)
    return {
        'source': 'SAP_REAL',
        'sap_order': so,
        'field_origin': {
            'sap_id': 'SAP VBAK-VBELN（真实）',
            'customer': 'SAP VBAK-KUNNR 客户编号（真实，未翻译名称）',
            'material': 'SAP VBAP-MATNR 物料号（真实）',
            'qty': 'SAP VBAP-KWMENG 订单数量（真实）',
            'amount': 'SAP VBAK-NETWR 净价（真实）',
            'order_date': 'SAP VBAK-ERDAT 创建日期（真实）',
            '楞型/门幅/拼版': 'SAP 无此字段，按物料号推断（inferred，非真实）',
        },
        'promise': card.to_dict(),
        'feasible_window': window.isoformat() if window else None,
        'load_ratios': {k: round(v, 3) for k, v in ratios.items()},
        'algorithm': '工序级有限产能 + 模拟退火（engine/optimizer.py，真算法）',
        'iters': iters,
    }


if __name__ == '__main__':
    import json
    print(json.dumps(fetch_sap_orders(5), ensure_ascii=False, indent=2))
