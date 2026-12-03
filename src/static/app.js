/* 交付链 · 交期承诺工作台 前端应用
   纯原生 JS，无框架无构建，直接由 Flask 静态目录提供。 */

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g,
  c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const n0 = n => (n == null || isNaN(n)) ? '-' : Number(n).toLocaleString('zh-CN');
const pct = (v, d = 0) => (v == null || isNaN(v)) ? '-' : (v * 100).toFixed(d) + '%';
const mmdd = s => s ? String(s).slice(5, 10).replace('-', '/') : '-';
const ymd = s => s ? String(s).slice(0, 10) : '-';
const sid = s => String(s || '').slice(-5);
const hhmm = s => s ? String(s).slice(11, 16) : '';

async function api(url, opts = {}) {
  const r = await fetch(url, opts);
  let j;
  try { j = await r.json(); } catch (e) { throw new Error('响应解析失败 HTTP ' + r.status); }
  if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
  return j;
}
const post = (u, d) => api(u, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d || {}) });

const state = { orders: [], status: null, dash: null, opt: null, cfg: null, promise: null, sel: null, selOpt: null, view: 'dash' };

const RES_NAME = { W1: '瓦线', P1: '水印印刷机', P2: '胶印机', D1: '模切机', G1: '粘箱机' };
const resName = c => (state.cfg && (state.cfg.resources || []).find(r => r.code === c) || {}).name || RES_NAME[c] || c;

/* ================= 路由 ================= */
const VIEWS = {
  dash: { t: '工作台总览', d: '本周产能、交付风险与智能体运行态', load: loadDash },
  orders: { t: '订单中心', d: 'SAP 销售订单与本系统询单池，统一出口做交期承诺', load: loadOrders },
  promise: { t: '交期答复单', d: '7+1 Agent 协同产出三档交期、把握度与前提条件', load: loadPromise },
  schedule: { t: '排程与产能', d: '有限产能工序级排程 + 模拟退火优化，含换型与前后道约束', load: loadSchedule },
  hots: { t: '人在回路 HOTS', d: '插单 / 缺料 / 故障三个决策节点，最终由计划专员拍板', load: loadHots },
  rsi: { t: '自演进 RSI', d: '偏差信号 → 优化候选 → 人工审阅 → 规则生效', load: loadRsi },
  eco: { t: '生态组件', d: 'openJiuwen 六个组件的接入状态、配置与真实调用', load: loadEco },
  integration: { t: '集成与审计', d: 'SAP / ERP 双向对接、MCP 对外接口与全链路审计', load: loadIntegration }
};

function go(view) {
  if (!VIEWS[view]) return;
  state.view = view;
  $$('#nav a').forEach(a => a.classList.toggle('active', a.dataset.view === view));
  $$('.view').forEach(v => v.classList.toggle('active', v.id === 'v-' + view));
  $('#pageTitle').textContent = VIEWS[view].t;
  $('#pageDesc').textContent = VIEWS[view].d;
  VIEWS[view].load().catch(e => console.warn(view, e));
}

/* ================= 通用渲染 ================= */
function kpi(k, v, unit, f, cls = '') {
  return `<div class="kpi ${cls}"><div class="k">${k}</div>
    <div class="v">${v}${unit ? `<small>${unit}</small>` : ''}</div>
    <div class="f">${f || '&nbsp;'}</div></div>`;
}
function emptyBox(t) { return `<div class="empty">${t}</div>`; }

async function loadStatus() {
  const s = await api('/api/status');
  state.status = s;
  const real = s.real_components || 0;
  $('#footReal').textContent = real;
  $('#cntEco').textContent = real + '/6';
  renderPills();
  return s;
}

function renderPills() {
  const s = state.status || {};
  const real = s.real_components || 0;
  const sap = state.dash ? state.dash.sap_online : null;
  $('#pills').innerHTML = [
    `<span class="pill ${sap ? 'ok' : 'warn'}"><span class="dot"></span>SAP ${sap ? '已连接' : '未连接'}</span>`,
    `<span class="pill ${real >= 4 ? 'ok' : 'warn'}"><span class="dot"></span>openJiuwen ${real}/6 真实 SDK</span>`,
    `<span class="pill"><span class="dot"></span>MCP :5001</span>`,
    `<span class="pill"><span class="dot"></span>${new Date().toLocaleDateString('zh-CN')}</span>`
  ].join('');
}

/* ================= 1. 工作台 ================= */
async function loadDash() {
  const [d, opt] = await Promise.all([api('/api/dashboard'), getOpt()]);
  state.dash = d;
  renderPills();
  $('#dashWeek').textContent = d.week_start;
  const imp = d.improvement || {};
  const m = opt.metrics || {};
  $('#kpiRow').innerHTML = [
    kpi('在产订单', n0(d.orders_total), '张',
      `询单待答复 <b>${d.inquiry}</b> 张 · 已确认 ${d.confirmed} 张`, ''),
    kpi('准时交付率', pct(d.on_time_rate), '',
      imp.on_time_rate ? `人工排程 ${pct(imp.on_time_rate.before)} → 算法 <b>${pct(imp.on_time_rate.after)}</b>` : '', 'b'),
    kpi('累计延误', n0(d.total_tardiness_days), '天',
      imp.total_tardiness_days && imp.total_tardiness_days.reduced_pct != null
        ? `较人工排程减少 <b>${imp.total_tardiness_days.reduced_pct}%</b>` : '', 'a'),
    kpi('智能体生态', `${d.real_components}<span style="font-size:16px;color:#94a3b8">/6</span>`, '组件',
      `累计调用 <b>${n0(d.ecosystem_calls)}</b> 次 · 待审候选 ${d.pending_candidates}`, 'g')
  ].join('');

  // 瓶颈负荷
  const load = d.bottleneck_load || {};
  const rows = Object.keys(load).sort();
  $('#dashLoad').innerHTML = rows.length ? rows.map(c => {
    const v = load[c];
    const cls = v > 0.85 ? 'over' : (v > 0.7 ? 'hot' : '');
    return `<div style="margin-bottom:11px">
      <div class="flex" style="justify-content:space-between;margin-bottom:2px">
        <span><b>${resName(c)}</b> <span class="mono" style="color:#94a3b8">${c}</span></span>
        <span class="mono" style="font-weight:600">${pct(v, 1)}</span>
      </div>
      <div class="bar-mini"><i class="${cls}" style="width:${Math.min(100, v * 100)}%"></i></div>
    </div>`;
  }).join('') + `<div class="sub" style="margin-top:8px">负荷红线 85%（RCCP 粗排硬约束）；插单槽 8% 已从可用产能中预留。</div>`
    : emptyBox('无负荷数据');

  // 优化效果
  const label = { total_tardiness_days: '总延误（天）', setup_minutes: '换型时间（分钟）', on_time_rate: '准时交付率', makespan_days: '完工周期（天）', cost: '目标函数值' };
  const fmt = (k, v) => k === 'on_time_rate' ? pct(v) : (k === 'cost' ? n0(v) : n0(v));
  $('#dashAlgo').textContent = opt.algo ? `${opt.algo.name} · ${opt.algo.iterations} 次迭代` : '';
  $('#dashImprove').innerHTML = `<table>
    <thead><tr><th>指标</th><th class="right">人工按交期排</th><th class="right">算法优化后</th><th class="right">变化</th></tr></thead><tbody>
    ${['total_tardiness_days', 'setup_minutes', 'on_time_rate', 'makespan_days'].map(k => {
      const x = imp[k] || {};
      let delta = '—';
      if (x.reduced_pct != null) delta = `<span class="st ok">↓ ${x.reduced_pct}%</span>`;
      else if (k === 'on_time_rate' && x.before != null && x.after != null) {
        const diff = (x.after - x.before) * 100;
        delta = diff > 0 ? `<span class="st ok">↑ ${diff.toFixed(0)}pp</span>` : (diff < 0 ? `<span class="st bad">↓ ${Math.abs(diff).toFixed(0)}pp</span>` : '持平');
      }
      return `<tr><td>${label[k]}</td><td class="right num">${fmt(k, x.before)}</td>
        <td class="right num"><b>${fmt(k, x.after)}</b></td><td class="right">${delta}</td></tr>`;
    }).join('')}
    </tbody></table>`;

  // 待办
  const todo = [];
  if (d.inquiry) todo.push({ t: `${d.inquiry} 张询单待答复`, s: '销售在等交期，超 10 分钟未答复视为响应超时', v: 'orders', b: '去答复' });
  if (d.pending_candidates) todo.push({ t: `${d.pending_candidates} 条 RSI 候选待审阅`, s: '批准后规则立即影响把握度计算', v: 'rsi', b: '去审阅' });
  if (d.sap_orders) todo.push({ t: `${d.sap_orders} 张 SAP 订单未回写`, s: '算完交期需回写销售订单计划行', v: 'integration', b: '去回写' });
  const risks = (opt.orders ? Object.values(opt.orders) : []).filter(o => o.tardiness_days > 0);
  if (risks.length) todo.push({ t: `${risks.length} 张订单存在延误`, s: '建议触发 HOTS 决策或调整排程', v: 'schedule', b: '看排程' });
  $('#dashTodo').innerHTML = todo.length ? todo.map(x => `
    <div style="display:flex;gap:10px;align-items:flex-start;padding:9px 0;border-bottom:1px dashed var(--line)">
      <div style="flex:1"><div style="font-weight:600;font-size:13px">${x.t}</div>
      <div class="sub">${x.s}</div></div>
      <button class="sm" data-goto="${x.v}">${x.b}</button>
    </div>`).join('') : emptyBox('暂无待办');

  // 智能体运行态
  const st = state.status || {};
  const comps = Object.entries(st.openJiuwen || {});
  $('#dashAgents').innerHTML = `
    <div class="flex" style="gap:6px;margin-bottom:10px">
      ${(st.agent_team || []).map(a => `<span class="tag ok" title="${esc(a.role)}">${esc(a.name)}</span>`).join('')}
    </div>
    <div class="kv">
      <div class="k">团队规模</div><div class="v">7 专家 + 1 总管（JiuwenSwarm 契约 ${st.agent_team ? st.agent_team.length : '-'} 个）</div>
      <div class="k">真实组件</div><div class="v">${st.real_components}/6 · 其余按接口降级运行</div>
      <div class="k">Skill 规范</div><div class="v">${st.skill_spec && st.skill_spec.valid ? '<span class="st ok">SKILL.md 校验通过</span>' : '<span class="st warn">未校验</span>'}</div>
      <div class="k">MCP 工具</div><div class="v mono">${(st.mcp_tools || []).join(' / ')}</div>
    </div>
    <div class="sub" style="margin-top:8px">${comps.filter(([, v]) => v.mode !== 'real_sdk').map(([k]) => k).join('、') || '全部组件均为真实 SDK'}</div>`;

  // 风险清单
  const all = opt.orders ? Object.values(opt.orders) : [];
  const sorted = all.slice().sort((a, b) => b.tardiness_days - a.tardiness_days || a.due.localeCompare(b.due));
  const customers = {}; state.orders.forEach(o => customers[o.id] = o);
  $('#dashRisk').innerHTML = `<table>
    <thead><tr><th>订单号</th><th>客户</th><th>承诺交期</th><th>预计完工</th><th class="right">延误</th><th>状态</th><th class="right">优先级</th></tr></thead><tbody>
    ${sorted.map(o => {
      const c = customers[o.order_id] || {};
      const stg = o.tardiness_days > 0 ? (o.status === 'confirmed' ? 'bad' : 'warn') : 'ok';
      return `<tr class="clickable" data-order="${esc(o.order_id)}">
        <td class="mono">${esc(o.order_id)}</td><td>${esc(c.customer || '-')}</td>
        <td class="num">${ymd(o.due)}</td><td class="num">${ymd(o.finish)}</td>
        <td class="right num">${o.tardiness_days > 0 ? `<span class="st ${stg}">${o.tardiness_days} 天</span>` : '<span class="st ok">按期</span>'}</td>
        <td>${o.status === 'confirmed' ? '<span class="st confirmed">已确认</span>' : '<span class="st new">询单</span>'}</td>
        <td class="right num">${o.priority}</td></tr>`;
    }).join('')}
    </tbody></table>`;
}

/* ================= 2. 订单中心 ================= */
async function loadOrders(force) {
  const list = await api('/api/orders');
  state.orders = list;
  $('#cntOrders').textContent = list.length;
  if (!state.sel) {
    const q = list.find(o => o.status === 'new') || list[0];
    state.sel = q ? q.id : null;
  }
  renderOrderTable();
}

function renderOrderTable() {
  const src = $('#ordSource').value, st = $('#ordStatus').value;
  const rows = state.orders.filter(o => (!src || o.source === src) && (!st || o.status === st));
  $('#ordCount').textContent = `${rows.length} / ${state.orders.length} 张`;
  $('#ordHint').textContent = state.sel ? `当前选中 ${state.sel}` : '未选中订单';
  $('#ordTable').innerHTML = rows.length ? `<table>
    <thead><tr><th style="width:34px"></th><th>订单号</th><th>客户</th><th>产品</th>
    <th class="right">数量</th><th>楞型 / 材质</th><th>交期</th><th class="right">优先级</th>
    <th>状态</th><th>来源</th><th class="right">操作</th></tr></thead><tbody>
    ${rows.map(o => `<tr class="clickable" data-order="${esc(o.id)}">
      <td><input type="radio" name="ord" ${state.sel === o.id ? 'checked' : ''} style="cursor:pointer"></td>
      <td class="mono">${esc(o.id)}</td>
      <td><b>${esc(o.customer)}</b></td>
      <td>${esc(o.product)}</td>
      <td class="right num">${n0(o.qty)}</td>
      <td><span class="mono">${esc(o.flute)}</span> <span class="sub">${esc(o.material)}</span></td>
      <td class="num">${ymd(o.due)}</td>
      <td class="right num">${o.priority >= 4 ? `<span class="st warn">${o.priority}</span>` : o.priority}</td>
      <td>${o.status === 'confirmed' ? '<span class="st confirmed">已确认</span>' : '<span class="st new">询单</span>'}</td>
      <td>${o.source === 'SAP' ? '<span class="st purple">SAP</span>' : '<span class="st gray">本系统</span>'}</td>
      <td class="right"><button class="sm ghost" data-calc="${esc(o.id)}">生成答复单 →</button></td>
    </tr>`).join('')}
    </tbody></table>` : emptyBox('没有符合条件的订单');
}

/* ================= 3. 交期答复单 ================= */
async function loadPromise() {
  if (!state.orders.length) await loadOrders();
  const sel = $('#promiseSel');
  if (!sel.options.length) {
    sel.innerHTML = state.orders.map(o =>
      `<option value="${esc(o.id)}">${esc(o.id)} · ${esc(o.customer)} · ${n0(o.qty)}只 · ${o.status === 'new' ? '询单' : '已确认'}</option>`).join('');
    const q = state.sel || (state.orders.find(o => o.status === 'new') || {}).id;
    if (q) sel.value = q;
  }
  if (state.promise) return;
  await calcPromise(sel.value);
}

async function calcPromise(oid) {
  const btn = $('#btnPromise');
  btn.disabled = true; btn.innerHTML = '<span class="spin"></span>计算中';
  try {
    const r = await post('/api/order', { order_id: oid });
    state.promise = r; state.sel = oid;
    renderFlow(r.flow);
    renderPlan(r.plan);
    renderPromise(r);
    renderPromiseGantt(r);
  } catch (e) {
    $('#promiseBody').innerHTML = `<div class="note red">${esc(e.message)}</div>`;
  } finally {
    btn.disabled = false; btn.textContent = '生成交期答复单';
  }
}

function renderFlow(flow) {
  $('#flowMeta').textContent = `${flow.length} 条协同消息`;
  const AV = { '接单': '接', '商务审批': '商', '价格': '价', '物料': '物', '排程': '排', '答复': '答', '异常': '异', '总管': '总' };
  $('#flow').innerHTML = flow.map((m, i) => `
    <div class="msg">
      <div class="av">${AV[m.agent] || esc(m.agent).slice(0, 1)}</div>
      <div class="body">
        <div class="who"><b>${esc(m.agent)}</b><span class="act">${i + 1}. ${esc(m.action)}</span>
          <span class="mid" title="E2A 消息 ID">${m.channel ? sid(m.channel.msg_id) : ''}</span></div>
        <div class="txt">${esc(m.result)}</div>
      </div>
    </div>`).join('');
}

function renderPlan(plan) {
  if (!plan) { $('#planBody').innerHTML = '<div class="empty">—</div>'; return; }
  $('#planMeta').textContent = `${plan.step_count} 步 · 跳过 ${plan.skip_count}`;
  const steps = plan.steps.map(s => `
    <div class="msg" style="padding:7px 0">
      <div class="body"><div class="who"><b>${esc(s.agent)}</b>
        <span class="mid">${s.seq}</span></div>
        <div class="txt">${esc(s.reason)}</div></div>
    </div>`).join('');
  const skipped = plan.skipped.length
    ? `<div class="sec mt">按订单特征跳过</div>${plan.skipped.map(x =>
        `<div class="sub">${esc(x.agent)}：${esc(x.reason)}</div>`).join('')}` : '';
  const ctx = plan.context || {};
  $('#planBody').innerHTML = `
    <div class="mono" style="font-size:12px;background:var(--panel-2);padding:9px;border-radius:6px;line-height:1.7">${esc(plan.dag)}</div>
    <div class="sec mt">执行链与依据</div>${steps}${skipped}
    <div class="sec mt">上下文引用</div>
    <div class="sub">${esc(ctx.note || '')}</div>
    <div class="sub">${esc(ctx.history || '')}</div>`;
}

function renderPromise(r) {
  const o = r.order, p = r.promise;
  $('#promiseMeta').textContent = `${o.id} · ${p.version || 'V1'}${p.version_note ? ' · ' + p.version_note : ''}`;
  const conf = p.confidence;
  const cls = conf >= 0.8 ? '' : (conf >= 0.65 ? 'low' : 'bad');
  const riskList = (p.risks || []).map(x => `<span class="tag warn">${esc(x)}</span>`).join('');
  $('#promiseBody').innerHTML = `
    <div class="kv" style="margin-bottom:14px">
      <div class="k">客户</div><div class="v"><b>${esc(o.customer)}</b></div>
      <div class="k">产品</div><div class="v">${esc(o.product)}｜${esc(o.flute)} 楞｜${esc(o.material)}</div>
      <div class="k">数量 / 客户交期</div><div class="v">${n0(o.qty)} 只 · ${ymd(o.due)}${o.priority >= 4 ? ' · <span class="st warn">急单</span>' : ''}</div>
      <div class="k">订单来源</div><div class="v">${esc(o.source || '本系统')}${o.sap_id ? ' · SAP ' + esc(o.sap_id) : ''}</div>
    </div>
    <div class="triple">
      <div class="dbox"><div class="t">最早可交</div><div class="v">${mmdd(p.earliest)}</div><div class="w">理想排程</div></div>
      <div class="dbox main"><div class="t">最可能交期</div><div class="v">${mmdd(p.likely)}</div><div class="w">对客户的承诺</div></div>
      <div class="dbox"><div class="t">最晚可交</div><div class="v">${mmdd(p.latest)}</div><div class="w">含缓冲的底线</div></div>
    </div>
    <div class="conf">
      <span class="sub" style="flex:0 0 auto">把握度</span>
      <div class="track"><div class="fill ${cls}" style="width:${conf * 100}%"></div></div>
      <span class="pct">${pct(conf)}</span>
    </div>
    <div class="sub" style="text-align:right">瓶颈负荷 ${Object.entries(r.load_ratios || {}).map(([k, v]) => `${resName(k)} ${pct(v, 0)}`).join(' · ')}</div>
    <div class="sec">前提条件</div>
    <ul class="li">${(p.conditions || []).map(c => `<li>${esc(c)}</li>`).join('') || '<li>无特殊前提</li>'}</ul>
    <div class="sec">触发重排的条件</div>
    <ul class="li">${(p.triggers || []).map(c => `<li>${esc(c)}</li>`).join('') || '<li>无</li>'}</ul>
    <div class="sec">风险项</div>
    <div class="tags">${riskList || '<span class="sub">无风险项</span>'}</div>`;
  renderConfBasis(p);
}

function renderConfBasis(p) {
  const risks = p.risks || [];
  const ruleNotes = risks.filter(x => String(x).indexOf('RSI规则生效') === 0);
  const base = risks.filter(x => String(x).indexOf('RSI规则生效') !== 0);
  const raw = 0.95 - 0.10 * base.length - 0.08 * ruleNotes.length;
  const floored = raw < 0.55;
  const noBuffer = p.confidence < 0.80;
  $('#confBasis').innerHTML = `
    <div class="kv">
      <div class="k">基准</div><div class="v">95%（历史按期率）</div>
      <div class="k">风险项</div><div class="v">${base.length} 项 × 10% = −${(base.length * 10)}%</div>
      <div class="k">RSI 规则</div><div class="v">${ruleNotes.length} 条 × 8% = −${(ruleNotes.length * 8)}%</div>
      <div class="k">计算结果</div><div class="v"><b>${pct(Math.max(0.55, raw))}</b>${floored ? '（已触下限 55%）' : ''} · 实际生效 ${pct(p.confidence)}</div>
    </div>
    <div class="sec">三档交期怎么来的</div>
    <ul class="li">
      <li><b>最可能</b> = 排程完工日 ${ymd(p.likely)}</li>
      <li><b>最晚</b> = 完工 + 1 个工作日 = ${ymd(p.latest)}</li>
      <li><b>最早</b> = ${noBuffer ? `把握度低于 80%，不加缓冲，等于最可能日` : `完工 − 1 个工作日（把握度 ≥80% 才给缓冲）`} = ${ymd(p.earliest)}</li>
    </ul>
    ${base.length ? `<div class="sec">风险项明细</div><ul class="li">${base.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
    ${ruleNotes.length ? `<div class="note amber" style="margin-top:10px">这张单已经被自演进规则命中，共扣 ${ruleNotes.length * 8} 个百分点。
      规则不是写在文档里的口号，它直接改了答复单上的数字——这就是 RSI 闭环生效的证据。</div>` : ''}`;
}

function renderPromiseGantt(r) {
  const g = r.gantt || [];
  if (!g.length) { $('#promiseGantt').innerHTML = emptyBox('无排程数据'); return; }
  const days = Array.from(new Set(g.map(x => x.day))).sort();
  const byRes = {};
  g.forEach(x => (byRes[x.resource] = byRes[x.resource] || []).push(x));
  $('#ganttMeta').textContent = `${days.length} 个工作日 · ${g.length} 段工序`;
  $('#promiseGantt').innerHTML = `
    <div class="gantt-wrap"><div class="gantt" style="min-width:600px">
      <div class="gt-head"><div class="lbl">机台</div><div class="scale">
        ${days.map((d, i) => `<div class="day" style="left:${i / days.length * 100}%;width:${100 / days.length}%">${mmdd(d)}</div>`).join('')}
      </div></div>
      ${Object.keys(byRes).map(res => {
        const items = byRes[res];
        const bars = days.map((d, i) => {
          const seg = items.filter(x => x.day === d);
          if (!seg.length) return '';
          const mine = seg.filter(x => x.order_id === r.order.id);
          const others = seg.length - mine.length;
          const w = 100 / days.length - 1.2;
          if (mine.length) {
            const m = mine[0];
            return `<div class="gt-bar s-confirmed" style="left:${i / days.length * 100 + .6}%;width:${w}%"
              title="${d} ${m.order_id}｜${m.minutes} 分钟·本单">本单 ${m.minutes}′</div>`;
          }
          return `<div class="gt-bar s-new" style="left:${i / days.length * 100 + .6}%;width:${w}%"
            title="${d} ${seg.map(x => x.order_id).join(', ')}">${others} 单</div>`;
        }).join('');
        return `<div class="gt-row"><div class="lbl">${esc(res)}</div><div class="gt-track">${bars}</div></div>`;
      }).join('')}
    </div></div>
    <div class="legend"><span><i style="background:#0d9488"></i>本单占机</span><span><i style="background:#3b82f6"></i>其他订单</span></div>`;
}

/* ================= 4. 排程与产能 ================= */
async function getOpt(force) {
  if (state.opt && !force) return state.opt;
  const r = await api('/api/schedule/optimize');
  state.opt = r;
  return r;
}

async function loadSchedule() {
  const btn = $('#btnOptimize');
  btn.disabled = true;
  const o = await getOpt();
  btn.disabled = false;
  const m = o.metrics || {};
  $('#optHint').textContent = o.algo
    ? `${o.algo.iterations} 次迭代 · seed ${o.algo.seed} · ${o.algo.elapsed_ms} ms${o.algo.cached ? ' · 命中缓存' : ''}`
    : '';
  $('#optKpi').innerHTML = [
    kpi('准时交付率', pct(m.on_time_rate), '', `${m.on_time_orders}/${m.orders_scheduled} 张按期`, 'b'),
    kpi('总延误', n0(m.total_tardiness_days), '天', `已确认 ${m.confirmed_tardiness_days || 0} 天 · 最大单张 ${m.max_tardiness_days || 0} 天`, 'a'),
    kpi('换型次数 / 时间', n0(m.setup_count), '次', `${n0(m.setup_minutes)} 分钟换型`, ''),
    kpi('完工周期', n0(m.makespan_days), '天', `目标函数值 ${n0(m.cost)}`, 'g')
  ].join('');
  renderOptGantt(o);
  $('#optExplain').innerHTML = `<ul class="li">${(o.explain || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>`;
  renderOptOrders(o);
  renderOptModel(o);
}

function businessDaysFrom(iso, n) {
  const out = []; const d = new Date(iso + 'T00:00:00');
  while (out.length < n) {
    const wd = d.getDay();
    if (wd !== 0 && wd !== 6) out.push(new Date(d.getTime()));
    d.setDate(d.getDate() + 1);
  }
  return out;
}

function renderOptGantt(o) {
  const mac = o.machines || {};
  const codes = Object.keys(mac);
  if (!codes.length) { $('#optGantt').innerHTML = emptyBox('无排程'); return; }
  let minA = Infinity, maxA = 0;
  codes.forEach(c => mac[c].jobs.forEach(j => { minA = Math.min(minA, j.start_abs); maxA = Math.max(maxA, j.end_abs); }));
  const base = Math.floor(minA / 480) * 480;
  const span = Math.max(480, Math.ceil((maxA - base) / 480) * 480);
  const nDay = span / 480;
  const weekStart = (state.dash && state.dash.week_start) || '2026-11-16';
  const startIdx = base / 480;
  const allDays = businessDaysFrom(weekStart, startIdx + nDay + 2).slice(startIdx, startIdx + nDay);
  const fmtDay = d => `${d.getMonth() + 1}/${d.getDate()}`;
  const dow = ['日', '一', '二', '三', '四', '五', '六'];

  const head = `<div class="gt-head"><div class="lbl">机台 / 日产能</div><div class="scale">
    ${allDays.map((d, i) => `<div class="day" style="left:${i / nDay * 100}%;width:${100 / nDay}%">${fmtDay(d)} 周${dow[d.getDay()]}</div>`).join('')}
  </div></div>`;

  const rows = codes.map(c => {
    const jobs = mac[c].jobs.slice().sort((a, b) => a.start_abs - b.start_abs);
    const grid = allDays.map((d, i) => `<div class="gt-grid" style="left:${i / nDay * 100}%"></div>`).join('');
    const bars = jobs.map(j => {
      const st = (o.orders[j.order_id] || {}).status || 'new';
      const left = (j.start_abs - base) / span * 100;
      const w = Math.max(0.6, (j.end_abs - j.start_abs) / span * 100);
      const tip = `${j.order_id} · ${j.start.slice(5, 16).replace('T', ' ')} → ${j.end.slice(5, 16).replace('T', ' ')} · 加工 ${j.run_min} 分钟`
        + (j.setup_min ? ` · 换型 ${j.setup_min} 分钟(${j.setup_from || '首件'} → ${j.key})` : '');
      const label = w > 5.5 ? sid(j.order_id) : '';
      const setup = j.setup_min ? `<div class="gt-bar s-setup" style="left:${(j.start_abs - j.setup_min - base) / span * 100}%;width:${Math.max(0.3, j.setup_min / span * 100)}%" title="换型 ${j.setup_min} 分钟：${esc(j.setup_from || '首件')} → ${esc(j.key)}"></div>` : '';
      return setup + `<div class="gt-bar s-${st}" style="left:${left}%;width:${w}%" title="${esc(tip)}">${esc(label)}</div>`;
    }).join('');
    return `<div class="gt-row"><div class="lbl">${esc(mac[c].name)}<span class="u">${c} · ${mac[c].daily_capacity} 分/日</span></div>
      <div class="gt-track">${grid}${bars}</div></div>`;
  }).join('');

  $('#optGantt').innerHTML = `<div class="gantt-wrap"><div class="gantt" style="min-width:820px">${head}${rows}</div></div>
    <div class="legend">
      <span><i style="background:#0d9488"></i>已确认订单</span>
      <span><i style="background:#3b82f6"></i>询单</span>
      <span><i style="background:#cbd5e1"></i>换型（setup）</span>
      <span>横轴 = 10 个工作日 × 480 分钟；条形宽度即真实加工时长，可看出谁在抢同一台机台</span>
    </div>`;
  $('#ganttLegend').textContent = `${codes.length} 台瓶颈机台 · ${o.optimized_sequence ? o.optimized_sequence.length : 0} 张订单`;
}

function renderOptOrders(o) {
  const rows = Object.values(o.orders || {}).sort((a, b) => b.tardiness_days - a.tardiness_days || a.due.localeCompare(b.due));
  $('#optOrders').innerHTML = `<table>
    <thead><tr><th>订单号</th><th>交期</th><th>完工</th><th class="right">延误</th><th>状态</th></tr></thead><tbody>
    ${rows.map(r => `<tr class="clickable" data-order="${esc(r.order_id)}">
      <td class="mono">${esc(r.order_id)}</td>
      <td class="num">${mmdd(r.due)}</td><td class="num">${mmdd(r.finish)}</td>
      <td class="right">${r.tardiness_days > 0 ? `<span class="st ${r.status === 'confirmed' ? 'bad' : 'warn'}">${r.tardiness_days} 天</span>` : '<span class="st ok">按期</span>'}</td>
      <td>${r.status === 'confirmed' ? '<span class="st confirmed">已确认</span>' : '<span class="st new">询单</span>'}</td>
    </tr>`).join('')}</tbody></table>`;
}

function renderOptModel(o) {
  const a = o.algo || {};
  const bm = (o.baseline || {}).metrics || {};
  $('#optModel').innerHTML = `
    <div class="grid g2" style="gap:14px">
      <div>
        <div class="kv">
          <div class="k">算法</div><div class="v">${esc(a.name || '-')}</div>
          <div class="k">迭代 / 种子</div><div class="v">${a.iterations} 次 · seed=${a.seed}（结果可复现）</div>
          <div class="k">转运约束</div><div class="v">后道开始 ≥ 前道结束 + ${a.transfer_min} 分钟</div>
          <div class="k">插单槽</div><div class="v">${pct(a.slot_ratio)} 产能预留，不参与正式排程</div>
          <div class="k">日有效产能</div><div class="v">480 × (1 − ${a.slot_ratio}) = 441 分钟/机台</div>
        </div>
      </div>
      <div>
        <div class="sec" style="margin-top:0">目标函数（多目标加权）</div>
        <div class="mono" style="font-size:12px;background:var(--panel-2);padding:10px;border-radius:7px;line-height:1.75">
          cost = 1500 × 已确认延误天数<br>
          &nbsp;&nbsp;&nbsp;&nbsp;+ 300 × 急单延误天数<br>
          &nbsp;&nbsp;&nbsp;&nbsp;+ 100 × 普通询单延误天数<br>
          &nbsp;&nbsp;&nbsp;&nbsp;+ 80 × 最大单张延误<br>
          &nbsp;&nbsp;&nbsp;&nbsp;+ 1 × 换型分钟 + 0.3 × 完工天数
        </div>
        <div class="sub mt">分层权重的作用：已确认订单延误 1 天的代价 = 5 倍急单 = 15 倍普通询单。
          早期用 500 时，退火会主动牺牲 2 天已确认去救 5 天急单——账面成本更低，业务上不可接受，
          所以把已确认权重提到 1500，让"动老客户"在数学上就不划算。</div>
      </div>
    </div>
    <div class="hr"></div>
    <div class="sub mb">序列对比（人工按交期 EDD vs 算法优化后）</div>
    <div class="grid g2" style="gap:14px">
      <div><div class="mono" style="font-size:11.5px;line-height:1.9">${((o.baseline || {}).sequence || []).map((x, i) => `${i + 1}. ${esc(x)}`).join('<br>')}</div>
        <div class="sub mt">人工：准时 ${bm.on_time_orders || 0}/${bm.orders_scheduled || 0} · 延误 ${bm.total_tardiness_days || 0} 天 · 换型 ${bm.setup_minutes || 0} 分</div></div>
      <div><div class="mono" style="font-size:11.5px;line-height:1.9;color:var(--brand-d)">${(o.optimized_sequence || []).map((x, i) => `${i + 1}. ${esc(x)}`).join('<br>')}</div>
        <div class="sub mt">算法：准时 ${o.metrics.on_time_orders || 0}/${o.metrics.orders_scheduled || 0} · 延误 ${o.metrics.total_tardiness_days || 0} 天 · 换型 ${o.metrics.setup_minutes || 0} 分</div></div>
    </div>`;
}

/* ================= 5. HOTS ================= */
async function loadHots() {
  const a = await api('/api/audit');
  const items = (a.items || []).filter(x => String(x.kind || '').startsWith('hots'));
  const KIND = { hots_insert_decision: '节点1 插单决策', hots_confirm_substitute: '节点2 缺料确认', hots_apply_recovery: '节点3 故障恢复' };
  $('#hotsAudit').innerHTML = items.length ? `<table>
    <thead><tr><th>时间</th><th>节点</th><th>决策</th><th>决策人</th><th>决策 ID</th></tr></thead><tbody>
    ${items.map(x => `<tr><td class="mono">${esc(x.time || '')}</td><td>${esc(KIND[x.kind] || x.kind)}</td>
      <td>${esc(x.action || x.plan || (x.approved === false ? '否决' : x.material || ''))}${x.has_v2 ? ' <span class="st ok">已生成 V2</span>' : ''}</td>
      <td>${esc(x.by || 'planner')}</td><td class="mono sub">${esc(String(x.decision_id || '').slice(0, 8))}</td></tr>`).join('')}
    </tbody></table>` : emptyBox('还没有人工决策记录，点上面的按钮走一遍');
}

async function doInsert() {
  const r = await post('/api/insert', { rush_order_id: '20261100190' });
  state.selOpt = null;
  $('#hots1Body').innerHTML = `
    <div class="note amber" style="margin-top:0">
      <b>异常 Agent 已算出影响范围：</b>急单 ${esc(r.rush_order)} 插入，与 ${r.affected_orders.length} 张已确认订单争抢瓦线。
    </div>
    <div class="sub mt mb">受影响的已确认订单：</div>
    <ul class="li">${r.affected_orders.map(o => `<li>${esc(o.id)} · ${esc(o.customer)} · ${n0(o.qty)} 只</li>`).join('')}</ul>
    <div class="opt-grid">
      ${r.options.map(o => `<div class="opt" data-opt="${esc(o.id)}">
        <div class="lbl"><span class="rd"></span>${esc(o.label)}</div>
        <div class="cost">${esc(o.cost)}</div><div class="imp">${esc(o.impact)}</div></div>`).join('')}
    </div>
    <button class="pri mt" id="btnDecide" disabled style="width:100%">确认选择 → 生成 V2 答复单</button>
    <div id="decisionBox"></div>`;
  $$('#hots1Body .opt').forEach(el => el.onclick = () => {
    $$('#hots1Body .opt').forEach(x => x.classList.remove('sel'));
    el.classList.add('sel'); state.selOpt = el.dataset.opt;
    $('#btnDecide').disabled = false;
  });
  $('#btnDecide').onclick = async () => {
    const b = $('#btnDecide'); b.disabled = true; b.innerHTML = '<span class="spin"></span>重排中';
    const d = await post('/api/decide', { option_id: state.selOpt });
    const v1 = d.promise_v1, v2 = d.promise_v2;
    const mc = d.mcp_calls || {};
    $('#decisionBox').innerHTML = `
      <div class="note" style="margin-top:12px">
        <b>${esc(d.action)}</b>：${esc(d.result)}
      </div>
      ${v1 && v2 ? `<div class="diff">
        <div class="col"><div class="h">V1 答复单</div><div class="d">${mmdd(v1.earliest)} / ${mmdd(v1.likely)} / ${mmdd(v1.latest)}</div>
          <div class="sub">把握度 ${pct(v1.confidence)}</div></div>
        <div class="col v2"><div class="h">V2 答复单（决策后）</div><div class="d">${mmdd(v2.earliest)} / ${mmdd(v2.likely)} / ${mmdd(v2.latest)}</div>
          <div class="sub">把握度 ${pct(v2.confidence)}</div></div>
      </div>
      <div class="sub mt">${esc(v2.version_note || '')}</div>` : ''}
      <div class="sec">本次真实调用的 MCP 工具</div>
      <div class="kv">
        ${Object.entries(mc).map(([k, v]) => `<div class="k mono">${esc(k)}</div><div class="v">${esc(toolLine(k, v))}</div>`).join('')}
      </div>
      <div class="sub mt">决策 ID ${esc(d.decision_id)} · 已写入审计流水，可回放撤销</div>`;
    b.disabled = false; b.textContent = '确认选择 → 生成 V2 答复单';
    state.opt = null;
    loadHots().catch(() => {});
  };
}

function toolLine(k, v) {
  if (!v) return '-';
  if (k === 'check_window') return `可行窗口 ${v.window || '-'} · 把握度 ${pct(v.confidence)} · 来源 ${v.source || '-'}`;
  if (k === 'check_load') return `${resName(v.resource) || v.resource || '-'} 负荷 ${pct(v.load)}（红线 ${pct(v.red_line)}）`;
  if (k === 'commit_order') return `订单 ${v.order_id || '-'} · 选项 ${v.option || '-'} · 状态 ${v.status || '-'} · ${v.decision_by || ''}`;
  return JSON.stringify(v);
}

async function hotsNode2(ok) {
  const d = await post('/api/hots/confirm_substitute', { approved: ok, material: '140g 牛卡替代 120g' });
  $('#hots2Body').innerHTML = `<div class="note ${ok ? '' : 'amber'}">
    <b>${ok ? '已批准' : '已否决'}</b>：${esc(d.result)}
    ${ok ? '<br><span class="sub">MRP 与排程已重跑，答复单升版为 V2</span>' : ''}
  </div><div class="sub mt">决策 ID ${esc(d.decision_id)} · 已审计</div>`;
  loadHots().catch(() => {});
}

async function hotsNode3(plan) {
  const d = await post('/api/hots/apply_recovery', { approved: true, plan });
  $('#hots3Body').innerHTML = `<div class="note">
    <b>已批准</b>：${esc(d.result)}
  </div><div class="sub mt">决策 ID ${esc(d.decision_id)} · 已审计</div>`;
  loadHots().catch(() => {});
}

/* ================= 6. RSI ================= */
async function loadRsi() {
  const r = await api('/api/rsi/signals');
  const hits = (r.memory_hits || []).length;
  $('#rsiStore').textContent = r.storage === 'real_sdk' ? 'agent-memory 真实 SDK（JiuwenMemory）' : '本地降级存储';
  $('#rsiHits').textContent = hits ? `${hits} 条（关键词 + 向量混合检索）` : '0 条';
  const stName = { pending: '待识别', candidate: '已生成候选', approved: '已采纳' };

  $('#rsiSignals').innerHTML = r.signals.length ? `<table>
    <thead><tr><th>偏差模式</th><th>场景</th><th class="right">把握度偏差</th><th class="right">延迟</th><th>状态</th></tr></thead><tbody>
    ${r.signals.map(s => `<tr><td><b>${esc(s.pattern)}</b></td><td class="sub">${esc(s.scenario)}</td>
      <td class="right num">${pct(s.conf_before)} → ${pct(s.conf_after)}</td>
      <td class="right num">${s.delay_days} 天</td>
      <td><span class="st ${s.status === 'pending' ? 'warn' : 'gray'}">${stName[s.status] || s.status}</span></td></tr>`).join('')}
    </tbody></table>` : emptyBox('暂无偏差信号，点左侧「识别偏差」生成');

  $('#rsiCands').innerHTML = r.candidates.length ? `<table>
    <thead><tr><th>候选规则</th><th>来源信号</th><th>状态</th><th class="right">操作</th></tr></thead><tbody>
    ${r.candidates.map(c => `<tr><td>${esc(c.rule)}</td><td class="mono sub">${esc(sid(c.signal_id))}</td>
      <td><span class="st ${c.status === 'pending' ? 'warn' : 'ok'}">${c.status === 'pending' ? '待审阅' : '已生效'}</span></td>
      <td class="right">${c.status === 'pending' ? `<button class="sm pri" data-approve="${esc(c.id)}">审阅通过</button>` : '—'}</td></tr>`).join('')}
    </tbody></table>` : emptyBox('点左侧「识别偏差 → 生成候选」');

  $('#rsiRules').innerHTML = r.active_rules.length ? r.active_rules.map(x => `
    <div style="display:flex;gap:10px;align-items:center;padding:9px 16px;border-bottom:1px solid #f8fafc">
      <span class="st ok">生效中</span><span style="flex:1">${esc(x.rule_text)}</span>
      <span class="mono sub">${esc(sid(x.id))}</span></div>`).join('')
    : emptyBox('暂无生效规则');

  $('#cntRsi').textContent = r.candidates.filter(c => c.status === 'pending').length || '';
}

/* ================= 7. 生态组件 ================= */
let ECO = null;
async function loadEco() {
  const d = await api('/api/ecosystem');
  ECO = d;
  const real = d.real_components;
  $('#ecoRealPill').className = 'pill ' + (real >= 4 ? 'ok' : 'warn');
  $('#ecoRealPill').textContent = `真实接入 ${real}/6 · 累计调用 ${Object.values(d.stats || {}).reduce((a, b) => a + b, 0)} 次`;
  $('#ecoGrid').innerHTML = d.components.map(c => {
    const isReal = c.mode === 'real_sdk';
    return `<div class="comp">
      <div class="ch">
        <div style="flex:1">
          <div class="nm">${esc(c.name)}
            <span class="st ${isReal ? 'ok' : 'warn'}">${isReal ? '真实 SDK' : (c.needs_server ? '契约降级' : '本地兜底')}</span>
          </div>
          <div class="pk">${esc(c.pkg)} · ${esc(c.title)}</div>
        </div>
      </div>
      <div class="cb">
        <div>${esc(c.purpose)}</div>
        <div class="cfg">
          ${(c.config || []).map(x => `<div class="row"><div class="k">${esc(x.k)}</div><div class="v">${esc(x.v)}</div></div>`).join('')}
          <div class="row"><div class="k">核验方式</div><div class="v" style="color:var(--brand-d)">${esc(c.verify)}</div></div>
        </div>
        <div id="probe-${c.key}"></div>
      </div>
      <div class="cf">
        <button class="sm pri" data-probe="${esc(c.key)}">发起真实调用</button>
        <span class="calls">${c.calls} 次${c.last_call ? ' · 最近 ' + esc(c.last_call) : ' · 未调用'}</span>
      </div>
    </div>`;
  }).join('');

  $('#ecoLog').innerHTML = (d.log || []).length ? d.log.map(x => `
    <div class="ln"><span class="t">${esc(x.time)}</span>
      <span class="c">${esc(x.component)}</span>
      <span class="ok ${x.ok ? 'y' : 'n'}">${x.ok ? '✓' : '✗'}</span>
      <span class="o">${esc(x.operation)} ${esc(x.args)} → ${esc(x.result)}</span>
      <span class="ms">${x.elapsed_ms}ms</span></div>`).join('') : emptyBox('暂无调用流水');

  const t = d.team || [];
  $('#ecoTeam').innerHTML = `<table><thead><tr><th>Agent</th><th>职责</th></tr></thead><tbody>
    ${t.map(a => `<tr><td><b>${esc(a.name)}</b><div class="mono sub">${esc(a.id)}</div></td><td class="sub">${esc(a.role)}</td></tr>`).join('')}
    </tbody></table>
    <div class="note mt">契约校验：${d.skill_spec && d.skill_spec.valid ? '<b>SKILL.md 通过</b>' : '<b>SKILL.md 未通过</b>'}
      · 团队 ${t.length} 个 Agent · 由 JiuwenSwarm 的 agent_template 契约约束</div>`;

  $('#ecoDag').innerHTML = `
    <div class="sec" style="margin-top:0">编排 DAG</div>
    <div class="mono" style="font-size:12px;line-height:2;background:var(--panel-2);padding:11px;border-radius:7px">
      ${(d.dag || []).map(x => esc(x)).join('<br>')}
    </div>
    <div class="sec">MCP 工具（agent-core ToolCard 定义，agent-protocol 承载）</div>
    <div class="tags">${(d.tools || []).map(x => `<span class="tag">${esc(x)}</span>`).join('')}</div>
    <div class="sec">Skill 规范校验</div>
    <div class="kv">
      <div class="k">SKILL.md</div><div class="v mono" style="font-size:11.5px">${esc((d.skill_spec || {}).path || '-')}</div>
      <div class="k">frontmatter</div><div class="v">${(d.skill_spec || {}).frontmatter ? '存在' : '缺失'} · name ${(d.skill_spec || {}).name ? '✓' : '✗'} · description ${(d.skill_spec || {}).description ? '✓' : '✗'}</div>
    </div>`;

  $$('#ecoGrid [data-probe]').forEach(b => b.onclick = () => probeComp(b));
}

async function probeComp(btn) {
  const key = btn.dataset.probe;
  const box = $('#probe-' + key);
  btn.disabled = true; btn.innerHTML = '<span class="spin"></span>调用中';
  try {
    const r = await post('/api/ecosystem/probe', { component: key });
    box.innerHTML = `<div class="probe-out">mode: ${esc(r.mode)}  ${r.elapsed_ms}ms\n${esc(JSON.stringify(r.result, null, 2))}</div>`;
  } catch (e) {
    box.innerHTML = `<div class="probe-out" style="color:#fca5a5">调用失败：${esc(e.message)}</div>`;
  } finally {
    btn.disabled = false; btn.textContent = '发起真实调用';
  }
}

/* ================= 8. 集成与审计 ================= */
async function loadIntegration() {
  const [st, au] = await Promise.all([api('/api/integration/status'), api('/api/audit')]);
  if (!state.orders.length) await loadOrders();
  const ad = st.adapter || {};
  $('#sapModeTag').textContent = ad.mode === 'odata' ? '生产模式' : (ad.mode === 'csv' ? '离线模式' : '演示模式');
  $('#sapMode').value = ad.mode || 'mock';
  if (!state._sapFormFilled) {
    $('#sapUrl').value = ad.base_url || '';
    $('#sapClient').value = ad.client || '';
    state._sapFormFilled = true;
  }
  $('#sapOnline').innerHTML = st.online ? '<span class="st ok">在线</span>' : '<span class="st bad">离线</span>';
  $('#sapStatus').innerHTML = `<div class="kv">
    <div class="k">模式</div><div class="v"><span class="st purple">${esc(ad.mode)}</span> ${esc(ad.base_url)}</div>
    <div class="k">认证</div><div class="v">${esc(ad.auth)} · client ${esc(ad.client)} · 超时 ${ad.timeout}s</div>
    <div class="k">健康检查</div><div class="v">${st.online ? '<span class="st ok">通过</span>' : `<span class="st bad">失败</span> <span class="sub">${esc((st.health || {}).error || '')}</span>`}</div>
    <div class="k">已缓存 SAP 订单</div><div class="v">${st.pulled_orders} 张</div>
    <div class="k">销售订单接口</div><div class="v mono" style="font-size:11px">${esc((st.endpoints || {}).sales_order)}</div>
    <div class="k">库存接口</div><div class="v mono" style="font-size:11px">${esc((st.endpoints || {}).stock)}</div>
  </div>`;
  $('#sapFields').innerHTML = `<table><thead><tr><th>SAP 字段</th><th>本系统字段</th></tr></thead><tbody>
    ${Object.entries(st.field_map || {}).map(([k, v]) => `<tr><td class="mono">${esc(v)}</td><td class="mono">${esc(k)}</td></tr>`).join('')}
  </tbody></table>`;

  const sapOrders = state.orders.filter(o => o.source === 'SAP');
  $('#sapOrders').innerHTML = sapOrders.length ? `<table>
    <thead><tr><th>销售订单</th><th>客户</th><th>物料</th><th class="right">数量</th><th>要求交期</th><th>销售员</th><th class="right">操作</th></tr></thead><tbody>
    ${sapOrders.map(o => `<tr><td class="mono">${esc(o.sap_id || o.id)}</td><td><b>${esc(o.customer)}</b></td>
      <td>${esc(o.product)}</td><td class="right num">${n0(o.qty)}</td><td class="num">${ymd(o.due)}</td>
      <td>${esc(o.sales_rep || '-')}</td>
      <td class="right"><button class="sm pri" data-push="${esc(o.id)}">算交期并回写</button></td></tr>`).join('')}
    </tbody></table>` : emptyBox('还没有从 SAP 拉取订单，点左上「拉取销售订单」');

  $$('#sapOrders [data-push]').forEach(b => b.onclick = () => pushSap(b));

  const mcp = st.mcp || {};
  $('#mcpBox').innerHTML = `<div class="kv">
    <div class="k">端点</div><div class="v mono">${esc(mcp.endpoint)}</div>
    <div class="k">协议</div><div class="v">MCP ${esc(mcp.protocol)} · Streamable HTTP (JSON-RPC 2.0)</div>
    <div class="k">工具</div><div class="v">${(mcp.tools || []).map(x => `<span class="tag">${esc(x)}</span>`).join(' ')}</div>
  </div>
  <div class="sec">外部调用示例</div>
  <div class="mono" style="font-size:11.5px;background:#0b1220;color:#a5f3fc;padding:11px;border-radius:7px;white-space:pre-wrap;line-height:1.7">curl -X POST http://127.0.0.1:5001/mcp \\
  -H "Content-Type: application/json" \\
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call",
       "params":{"name":"check_window",
                 "arguments":{"order_id":"20261100187"}}}'</div>
  <div class="sub mt">ERP / CRM / 外部 Agent 不必接我的界面，直接按 MCP 协议调工具即可。</div>`;

  $('#sapLog').innerHTML = (st.log || []).length ? st.log.map(x => `
    <div class="ln"><span class="t">${esc(x.time)}</span>
      <span class="c">${esc(x.action)}</span>
      <span class="ok ${x.ok ? 'y' : 'n'}">${x.ok ? '✓' : '✗'}</span>
      <span class="o">${esc(JSON.stringify(x.detail))} ${esc(x.note || '')}</span>
      <span class="ms">${x.elapsed_ms}ms</span></div>`).join('') : emptyBox('暂无 SAP 调用');

  const KIND = {
    sap_pull: '拉取 SAP 订单', sap_push: '回写交期到 SAP', sap_configure: '修改 SAP 配置',
    sap_reset: '清空 SAP 缓存', rsi_approve: 'RSI 规则批准', ecosystem_probe: '组件核验',
    hots_insert_decision: '插单决策', hots_confirm_substitute: '缺料确认', hots_apply_recovery: '故障恢复'
  };
  $('#auditCount').textContent = `${au.count} 条记录`;
  $('#auditTable').innerHTML = (au.items || []).length ? `<table>
    <thead><tr><th>时间</th><th>类型</th><th>详情</th></tr></thead><tbody>
    ${au.items.map(x => {
      const d = { ...x }; delete d.ts; delete d.time; delete d.kind;
      return `<tr><td class="mono">${esc(x.time || '')}</td>
        <td><span class="st ${String(x.kind || '').startsWith('hots') ? 'warn' : 'purple'}">${esc(KIND[x.kind] || x.kind)}</span></td>
        <td class="mono sub" style="font-size:11px">${esc(JSON.stringify(d))}</td></tr>`;
    }).join('')}</tbody></table>` : emptyBox('暂无审计记录');
}

async function pullSap() {
  const b = $('#btnSapPull'); b.disabled = true; b.innerHTML = '<span class="spin"></span>拉取中';
  try {
    const r = await post('/api/integration/sap/pull', { top: 50 });
    if (!r.ok) throw new Error(r.error || '拉取失败');
    await loadOrders(true);
    await loadIntegration();
    $('#sapTestOut').innerHTML = `<div class="note">已从 <span class="mono">${esc(r.endpoint)}</span> 拉取 <b>${r.count}</b> 张销售订单，缓存共 ${r.cached} 张。</div>`;
  } catch (e) {
    $('#sapTestOut').innerHTML = `<div class="note red">拉取失败：${esc(e.message)}</div>`;
  } finally { b.disabled = false; b.textContent = '拉取销售订单'; }
}

async function pushSap(btn) {
  const id = btn.dataset.push;
  btn.disabled = true; btn.innerHTML = '<span class="spin"></span>回写中';
  try {
    const r = await post('/api/integration/sap/push', { id });
    const p = r.promise || {};
    btn.outerHTML = `<span class="st ok">已回写 ${mmdd(p.likely)}</span>`;
    $('#sapTestOut').innerHTML = `<div class="note">订单 ${esc(id)}：最可能 <b>${ymd(p.likely)}</b>，最晚 ${ymd(p.latest)}，把握度 ${pct(p.confidence)}；
      已 PATCH 到 <span class="mono">A_SalesOrder('${esc((r.order || {}).sap_id || id)}')</span>，计划行日期已更新。</div>`;
  } catch (e) {
    btn.disabled = false; btn.textContent = '算交期并回写';
    $('#sapTestOut').innerHTML = `<div class="note red">回写失败：${esc(e.message)}</div>`;
  }
}

/* ================= 事件绑定 ================= */
$('#nav').addEventListener('click', e => {
  const a = e.target.closest('a[data-view]');
  if (a) go(a.dataset.view);
});
document.body.addEventListener('click', e => {
  const g = e.target.closest('[data-goto]');
  if (g) { go(g.dataset.goto); return; }
  const c = e.target.closest('[data-calc]');
  if (c) {
    state.promise = null;
    go('promise');
    $('#promiseSel').value = c.dataset.calc;
    calcPromise(c.dataset.calc);
    return;
  }
  const row = e.target.closest('tr[data-order]');
  if (row && !e.target.closest('button,input')) {
    state.sel = row.dataset.order;
    if (state.view === 'orders') renderOrderTable();
    if (state.view === 'promise') { state.promise = null; $('#promiseSel').value = state.sel; calcPromise(state.sel); }
  }
  const ap = e.target.closest('[data-approve]');
  if (ap) {
    ap.disabled = true; ap.innerHTML = '<span class="spin"></span>生效中';
    post('/api/rsi/approve', { candidate_id: ap.dataset.approve }).then(() => loadRsi());
  }
});

$('#ordSource').onchange = renderOrderTable;
$('#ordStatus').onchange = renderOrderTable;
$('#btnOrdPull').onclick = async function () {
  this.disabled = true; this.innerHTML = '<span class="spin"></span>拉取中';
  try {
    const r = await post('/api/integration/sap/pull', { top: 50 });
    if (!r.ok) throw new Error(r.error || '拉取失败');
    await loadOrders(true);
    $('#ordHint').textContent = `已从 SAP 拉取 ${r.count} 张`;
  } catch (e) { $('#ordHint').textContent = '拉取失败：' + e.message; }
  this.disabled = false; this.textContent = '从 SAP 拉取订单';
};
$('#btnOrdCalc').onclick = () => {
  if (!state.sel) { $('#ordHint').textContent = '请先在列表里选中一张订单'; return; }
  state.promise = null; go('promise');
  $('#promiseSel').value = state.sel;
  calcPromise(state.sel);
};

$('#btnPromise').onclick = () => { state.promise = null; calcPromise($('#promiseSel').value); };
$('#promiseSel').onchange = () => { state.promise = null; calcPromise($('#promiseSel').value); };

$('#btnOptimize').onclick = async function () {
  this.disabled = true; this.innerHTML = '<span class="spin"></span>计算中';
  await getOpt(true);
  await loadSchedule();
  this.disabled = false; this.textContent = '重新计算排程';
};

$('#btnInsert').onclick = doInsert;
$('#btnSubOk').onclick = () => hotsNode2(true);
$('#btnSubNo').onclick = () => hotsNode2(false);
$('#btnRecNight').onclick = () => hotsNode3('night_shift');
$('#btnRecSwitch').onclick = () => hotsNode3('switch_machine');

$('#btnDetect').onclick = async function () {
  this.disabled = true; this.innerHTML = '<span class="spin"></span>识别中';
  await post('/api/rsi/detect', {});
  await loadRsi();
  this.disabled = false; this.textContent = '识别偏差 → 生成候选';
};
$('#btnRsiRefresh').onclick = loadRsi;

$('#btnSapSave').onclick = async function () {
  this.disabled = true; this.innerHTML = '<span class="spin"></span>测试中';
  try {
    const r = await post('/api/integration/configure', {
      mode: $('#sapMode').value, base_url: $('#sapUrl').value,
      username: $('#sapUser').value, password: $('#sapPass').value
    });
    await loadIntegration();
    const online = state.dash && state.dash.sap_online;
    $('#sapTestOut').innerHTML = `<div class="note ${online ? '' : 'amber'}">
      已切换为 <b>${esc(r.mode)}</b> 模式，网关 ${esc(r.base_url)}。
      ${online ? '连接测试通过。' : '连接未通过，请检查网关地址与认证（mock 模式不需要真实 SAP）。'}</div>`;
  } catch (e) {
    $('#sapTestOut').innerHTML = `<div class="note red">${esc(e.message)}</div>`;
  } finally { this.disabled = false; this.textContent = '保存并测试连接'; }
};
$('#btnSapPull').onclick = pullSap;
$('#btnSapReset').onclick = async function () {
  await post('/api/integration/sap/reset', {});
  await loadOrders(true); await loadIntegration();
  $('#sapTestOut').innerHTML = '<div class="note">已清空 SAP 订单缓存。</div>';
};

/* ================= 启动 ================= */
(async function boot() {
  try {
    await Promise.all([loadStatus(), api('/api/config').then(c => state.cfg = c), loadOrders(true)]);
    state._sapFormFilled = false;
    go('dash');
  } catch (e) {
    document.body.insertAdjacentHTML('afterbegin',
      `<div style="position:fixed;top:0;left:0;right:0;background:#b91c1c;color:#fff;padding:8px 16px;z-index:99;font-size:13px">启动失败：${esc(e.message)}</div>`);
  }
})();
