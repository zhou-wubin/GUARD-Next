// Guard Atlas 默认覆盖全部国家，湖南重点国可单独筛选。按国家看风险热度、与上一周期的变化、
// 机会信号、在管项目敞口和当地信源覆盖；国家详情按 6 大优势产业拆开。
// 数据全部来自已采集事件，态势摘要也是用统计数字拼的，不额外调用大模型。
import { api, badge, can, dataBadge, empty, fmtDate, html, industry, mount, navigate, raw, safeUrl, sevBadge, state, toast, zh } from '../app.js';
import { columnChart, legend, redrawOnResize } from '../viz.js';
import { listPreview, pageLinks, pageNumber } from '../lists.js';
import { latestNewsSection, loadLatestNews } from './latest-news.js';

const WINDOWS = [[30, '近 30 天'], [90, '近 90 天'], [365, '近一年']];
const HEAT = { high: ['热度高', 'red'], medium: ['热度中', 'amber'], low: ['热度低', ''], none: ['无风险事件', ''] };
const SERIES = [{ key: 'risk', label: '风险事件', cls: 's-risk' }, { key: 'opportunity', label: '机会信号', cls: 's-opp' }];
const STEP = { 30: '按天', 90: '按周', 365: '按月' };

const heatBadge = (h) => badge(`${HEAT[h.level][0]} · ${h.score}`, HEAT[h.level][1]);
// 与上一周期比：带正负号的文字，不靠颜色表达。上一周期没采全时（刚开始采集）不比，避免「暴增」的假象
let canCompare = false;
// 看全部 54 国时，给重点国加个标记
let markFocus = false;
const focusBadge = (c) => (markFocus && c.focus ? html` <span class="badge">重点国</span>` : '');
const delta = (now, prev) => (!canCompare ? '上一周期数据不全，暂不对比'
  : now === prev ? '与上一周期持平' : `比上一周期 ${now > prev ? '+' : '−'}${Math.abs(now - prev)}`);
const shortDelta = (now, prev) => (!canCompare || now === prev ? '' : `${now > prev ? '+' : '−'}${Math.abs(now - prev)}`);

function windowTabs(days) {
  return html`<div class="filters" role="group" aria-label="时间范围">${WINDOWS.map(([d, label]) =>
    html`<button type="button" class="btn sm ${d === days ? 'primary' : ''}" data-days="${d}" aria-pressed="${d === days}">${label}</button>`)}</div>`;
}

// 单一系列的横向条形清单：数值直接写在条后面，不靠颜色表达
function barList(rows, variant) {
  if (!rows.length) return html`<p class="muted small">这段时间没有数据。</p>`;
  const max = Math.max(1, ...rows.map(([, n]) => n));
  return html`<ul class="bar-list">${rows.map(([label, n]) => html`<li><span class="label">${label}</span>
    <span class="track"><span class="bar ${variant}" style="width:${Math.max(2, (n / max) * 100)}%"></span></span><span class="n">${n}</span></li>`)}</ul>`;
}

// 国家详情里的 6 大产业：一行一个产业，风险、机会分开数；不属于 6 大产业的事件在表下注明
function focusTable(d) {
  const n = (v) => (v ? html`<span class="num">${v}</span>` : html`<span class="muted">—</span>`);
  const rest = d.other_industries.filter(([, c]) => c);
  return html`<div class="table-wrap"><table>
      <thead><tr><th>产业</th><th>风险</th><th>机会</th></tr></thead>
      <tbody>${d.focus_industries.map((r) => html`<tr><td>${r.name}</td><td>${n(r.risk)}</td><td>${n(r.opportunity)}</td></tr>`)}</tbody>
    </table></div>
    ${rest.length ? html`<p class="small muted" style="margin-top:8px">不属于 6 大产业：${rest.map(([k, c]) => `${industry(k)} ${c}`).join(' · ')}。
      其中「其他」多是安全、公共卫生等综合事件，对所有产业都有影响。</p>` : ''}`;
}

function chips(rows) {
  if (!rows.length) return html`<p class="muted small">这段时间的报道里没有识别出。</p>`;
  return html`<div class="chips">${rows.map(([name, n]) => html`<span class="chip">${name} <span class="muted">${n}</span></span>`)}</div>`;
}

function oppMeta(d) {
  if (!d) return '';
  const parts = [d.issuer && `发起方 ${d.issuer}`, d.amount && `金额 ${d.amount}`,
    d.deadline && (d.days_left < 0 ? `已于 ${d.deadline} 截止` : `截止 ${d.deadline}（剩 ${d.days_left} 天）`),
    d.stage && zh('opportunity_stages', d.stage)].filter(Boolean);
  return parts.length ? html`<div class="small muted">${parts.join(' · ')}</div>` : '';
}

function eventItem(e) {
  const variant = e.kind === 'opportunity' ? 'opp' : { high: 'red', medium: 'amber' }[e.severity] || '';
  return html`<article class="item ${variant}">
    <div class="meta">${e.kind === 'opportunity' ? badge(zh('opportunity_types', e.opportunity_type) || '机会信号', 'opp') : sevBadge(e.severity)}
      <span>${fmtDate(e.event_date)} · ${e.source_count} 个信源</span>${e.china_related ? badge('涉中资') : ''}${dataBadge(e.data_status)}</div>
    <h3 class="item-title"><a href="#/events?id=${e.id}">${e.title}</a></h3>
    ${oppMeta(e.detail)}
    ${e.risk_tags?.length ? html`<div class="badges">${e.risk_tags.map((t) => badge(zh('risk_tags', t)))}</div>` : ''}
  </article>`;
}

function projectsCell(c) {
  if (!c.projects) return html`<span class="muted">—</span>`;
  return html`${c.projects} 个${c.pending ? html` <span class="badge amber">待核实 ${c.pending}</span>` : ''}${c.direct ? html` <span class="badge red">已核实 ${c.direct}</span>` : ''}`;
}

function sourcesCell(c) {
  return c.coverage_gap ? html`<span class="badge amber" title="有项目或有动态，但没有当地信源">缺当地信源</span>` : html`<span class="num">${c.local_sources}</span>`;
}

function countryRow(c) {
  const d = shortDelta(c.risk, c.risk_prev);
  return html`<tr class="clickable" data-c="${c.country}" tabindex="0">
    <td><b>${c.name}</b>${focusBadge(c)}${c.followed ? html` <span class="badge brand">已关注</span>` : ''}<div class="muted small">${c.region_zh}</div></td>
    <td>${heatBadge(c.heat)}</td>
    <td><span class="num">${c.risk}</span>${d ? html` <span class="muted small" title="与上一周期相比">${d}</span>` : ''}
      <div class="muted small">${[c.severity.high && `高 ${c.severity.high}`, c.severity.medium && `中 ${c.severity.medium}`].filter(Boolean).join(' · ')}</div></td>
    <td><div class="badges">${c.top_tags.map(([t, n]) => badge(`${zh('risk_tags', t)} ${n}`))}</div></td>
    <td class="num">${c.opportunity || '—'}</td>
    <td class="num">${c.china_related || '—'}</td>
    <td>${projectsCell(c)}</td>
    <td>${sourcesCell(c)}</td>
    <td class="mono small">${fmtDate(c.last_event)}</td>
  </tr>`;
}

// 手机上表格太挤，换成卡片
function countryCard(c) {
  const d = shortDelta(c.risk, c.risk_prev);
  return html`<a class="country-card" href="#/atlas?c=${c.country}">
    <div class="head"><b>${c.name}</b>${focusBadge(c)}<span class="muted small">${c.region_zh}</span>${heatBadge(c.heat)}</div>
    <div class="small">风险 ${c.risk}${d ? `（${d}）` : ''} · 机会 ${c.opportunity} · 项目 ${c.projects}${c.pending ? ` · 待核实 ${c.pending}` : ''}</div>
    ${c.top_tags.length ? html`<div class="badges">${c.top_tags.map(([t, n]) => badge(`${zh('risk_tags', t)} ${n}`))}</div>` : ''}
    ${c.coverage_gap ? html`<span class="badge amber">缺当地信源</span>` : ''}
  </a>`;
}

async function renderOverview(root, days, params) {
  const scope = params.scope === 'focus' ? 'focus' : 'all';
  const d = await api(`/atlas?days=${days}&scope=${scope}`);
  canCompare = d.comparable;
  markFocus = scope === 'all';
  const f = state.meta.focus || {};
  const t = d.totals;
  const region = d.regions[params.region] ? params.region : '';
  const q = (params.q || '').trim();
  const rows = d.countries.map((c) => ({ ...c, region_zh: d.regions[c.region] || '' }))
    .filter((c) => (!region || c.region === region) && (!q || c.name.includes(q) || c.country.includes(q.toUpperCase())));
  const active = rows.filter((c) => c.active || c.projects);
  const quiet = rows.filter((c) => !c.active && !c.projects);
  const hot = d.countries.filter((c) => c.heat.level === 'high').length;

  mount(root, html`
    <div class="page-head"><div><h1>国别研究终端</h1><p>${scope === 'focus'
      ? `当前筛选湖南 ${d.focus_total} 个重点国（口径：${f.source || '湖南省对非经贸合作三年行动计划'}）`
      : `覆盖非洲全部 ${t.countries} 国`}：风险热度、与上一周期的变化、机会信号、在管项目敞口和当地信源覆盖，全部由已采集的事件统计。</p></div></div>
    ${windowTabs(days)}
    <section class="atlas-matrix-panel" aria-label="国别事件热度矩阵"><div><div class="atlas-matrix-label">COUNTRY SIGNAL MATRIX / ${days} DAYS</div><div class="atlas-matrix-grid">
      ${d.countries.map(c=>html`<a class="atlas-matrix-tile" data-level="${c.heat.level}" href="#/atlas?c=${c.country}&days=${days}" aria-label="${c.name}，风险事件 ${c.risk}，机会信号 ${c.opportunity}"><strong>${c.name}</strong><span>${c.country} · ${c.risk} / ${c.opportunity}</span></a>`)}</div><div class="atlas-matrix-legend"><span><i></i>未采集到风险事件</span><span><i></i>低热度</span><span><i></i>中热度</span><span><i></i>高热度</span></div></div>
      <aside class="atlas-matrix-notes"><div class="atlas-matrix-stat"><strong>${t.active}<small> / ${t.countries}</small></strong><span>有入库动态的国家</span></div><div><h3>事件热度，不是投资评级</h3><p>色阶沿用既有事件热度口径；每格依次列出风险事件与机会信号数。</p></div><div><h3>覆盖与证据</h3><p>无记录不代表无风险。点击国家可核对事件、项目敞口与当地信源覆盖。</p></div></aside></section>
    <div class="kpis kpis-5">
      <div class="kpi"><span>有动态的国家</span><b>${t.active}<small class="of"> / ${t.countries}</small></b><small>其中 ${t.project_countries} 个有在管项目</small></div>
      <div class="kpi ${hot ? 'red' : ''}"><span>热度高的国家</span><b>${hot}</b><small>风险热度 ≥ 9</small></div>
      <div class="kpi"><span>风险事件</span><b>${t.risk}</b><small>高风险 ${t.high} 个 · ${delta(t.risk, t.risk_prev)}</small></div>
      <div class="kpi opp"><span>机会信号</span><b>${t.opportunity}</b><small><a href="#/radar?days=${days}">去机会雷达看匹配 →</a></small></div>
      <div class="kpi ${t.coverage_gaps ? 'amber' : ''}"><span>信源缺口</span><b>${t.coverage_gaps}</b><small>有项目或有动态，但没有当地信源</small></div>
    </div>
    <div class="card flat"><form class="filters" id="atlasFilters">
      <div class="seg" role="group" aria-label="范围">
        <button type="button" class="btn sm ${scope === 'all' ? 'primary' : ''}" data-scope="all" aria-pressed="${scope === 'all'}">全部 54 国</button>
        <button type="button" class="btn sm ${scope === 'focus' ? 'primary' : ''}" data-scope="focus" aria-pressed="${scope === 'focus'}">湖南重点国 · ${d.focus_total}</button>
      </div>
      <div class="seg" role="group" aria-label="区域">
        <button type="button" class="btn sm ${region ? '' : 'primary'}" data-region="">全部区域</button>
        ${Object.entries(d.regions).map(([k, v]) => html`<button type="button" class="btn sm ${region === k ? 'primary' : ''}" data-region="${k}">${v}</button>`)}
      </div>
      <input name="q" placeholder="搜国家名或代码" value="${q}" aria-label="搜国家" />
    </form></div>
    <div class="info-note">${d.rule}。区域按联合国地理分区。有在管项目的国家排在前面；点一行看国家详情。</div>

    ${active.length ? html`<section aria-label="有动态或项目的国家">${listPreview(active, (items) => html`
      <div class="card flat desktop-only" style="padding:0"><div class="table-wrap"><table>
      <thead><tr><th>国家</th><th>风险热度</th><th>风险事件</th><th>主要风险</th><th>机会</th><th>涉中资</th><th>在管项目</th><th>当地信源</th><th>最近事件</th></tr></thead>
      <tbody>${items.map(countryRow)}</tbody></table></div></div>
      <div class="country-cards mobile-only">${items.map(countryCard)}</div>`, { size: 8, label: '查看更多国家' })}</section>`
      : quiet.length ? '' : html`<div class="card flat">${empty('没有符合条件的国家', '换个区域或国家名。')}</div>`}

    ${quiet.length ? html`<section class="card flat"><div class="section-head"><h2>这段时间没有动态的国家 ${quiet.length} 个</h2>
        <span class="muted">没有采集到事件，不代表没有风险；当地信源为 0 的国家尤其要留意</span></div>
      ${listPreview(quiet, (items) => html`<div class="quiet-grid">${items.map((c) => html`<a href="#/atlas?c=${c.country}&days=${days}">${c.name}
        <span class="muted small">${c.local_sources ? `${c.local_sources} 个当地信源` : '无当地信源'}</span></a>`)}</div>`,
        { size: 8, label: '查看更多无动态国家' })}</section>` : ''}`);

  root.querySelectorAll('tr[data-c]').forEach((tr) => {
    const open = () => navigate('atlas', { c: tr.dataset.c, days });
    tr.addEventListener('click', open);
    tr.addEventListener('keydown', (e) => { if (e.key === 'Enter') open(); });
  });
  const go = (patch) => navigate('atlas', Object.fromEntries(Object.entries({ days, region, q, scope: scope === 'focus' ? 'focus' : '', ...patch })
    .filter(([, v]) => v)));
  root.querySelectorAll('[data-region]').forEach((b) => b.addEventListener('click', () => go({ region: b.dataset.region })));
  root.querySelectorAll('[data-scope]').forEach((b) => b.addEventListener('click', () => go({ scope: b.dataset.scope === 'focus' ? 'focus' : '' })));
  const form = root.querySelector('#atlasFilters');
  form.addEventListener('submit', (e) => { e.preventDefault(); go({ q: form.q.value.trim() }); });
  form.q.addEventListener('change', () => go({ q: form.q.value.trim() }));
}

async function renderCountry(root, iso, days) {
  const d = await api(`/atlas/${encodeURIComponent(iso)}?days=${days}`);
  canCompare = d.comparable;
  const t = d.totals;
  const p = d.profile || {};
  const pending = d.projects.reduce((s, x) => s + x.pending, 0);
  const events = (items) => html`<div class="list">${items.map(eventItem)}</div>`;
  const lists = [
    d.risks.length && html`<section><div class="section-head"><h2>风险事件</h2>
      <a class="small" href="#/events?country=${d.country}&kind=risk">查看该国风险事件库 →</a></div>
      ${listPreview(d.risks, events, { label: '查看更多本期风险' })}</section>`,
    d.opportunities.length && html`<section><div class="section-head"><h2>机会信号</h2><a class="small" href="#/radar?country=${d.country}&days=${days}">在机会雷达看匹配 →</a></div>
      ${listPreview(d.opportunities, events, { label: '查看更多本期机会' })}</section>`,
  ].filter(Boolean);

  mount(root, html`
    <div class="page-head"><div>
      <a class="small" href="#/atlas?days=${days}">← 全部国家</a>
      <h1>${d.name}</h1>
      <div class="badges">
        <a class="btn sm" href="#/radar-procurement?country=${iso}&days=${days}">当地采购</a>
        <a class="btn sm" href="#/radar-deadlines?country=${iso}&days=${days}">投标截止日历</a>
      </div>
      <div class="badges" style="margin-top:6px">${d.focus ? badge('重点国', 'brand') : ''}${heatBadge(d.heat)}<span class="muted small">${d.rule}</span></div></div>
      <div class="right">
        ${can('analyst') ? html`<button type="button" class="btn sm" id="followBtn" ${d.followed ? raw('disabled') : ''}>${d.followed ? '已关注' : '关注这个国家'}</button>` : ''}
        <a class="btn sm" href="#/events?country=${d.country}">在事件库查看全部</a>
      </div>
    </div>
    ${windowTabs(days)}

    <section class="card profile-card">
      <dl class="profile">
        <div><dt>区域</dt><dd>${p.region_zh || '—'}</dd></div>
        <div><dt>首都</dt><dd>${p.capital || '—'}</dd></div>
        <div><dt>商务语言</dt><dd>${p.languages || '—'}</dd></div>
        <div><dt>货币</dt><dd>${p.currency ? `${p.currency}（${p.currency_code}）` : '—'}</dd></div>
        <div><dt>当地信源</dt><dd>${d.sources.length ? `${d.sources.length} 个` : html`<span class="badge amber">没有</span>`}</dd></div>
      </dl>
      <p class="summary"><b>态势摘要</b>${d.summary}</p>
    </section>

    <section class="card flat" aria-labelledby="countryKnowledge">
      <div class="section-head"><h2 id="countryKnowledge">法规与商务资料</h2>
        <a class="btn sm" href="#/ask?q=${encodeURIComponent(d.name + '的国别资料')}">在 Ask 查询 →</a></div>
      <p class="small muted">本地法规目录 ${d.knowledge.count} 份 · 已收录官方资料 ${d.knowledge.public_clauses} 条</p>
      <div class="chips" style="margin-top:8px">
        <a class="chip" href="${safeUrl(d.knowledge.repository)}" target="_blank" rel="noopener noreferrer">GitHub 法规目录 ↗</a>
        ${d.knowledge.links.map((item) => html`<a class="chip" href="${safeUrl(item.url)}" target="_blank" rel="noopener noreferrer">${item.label} ↗</a>`)}
      </div>
    </section>

    <div class="kpis">
      <div class="kpi ${t.severity.high ? 'red' : ''}"><span>风险事件</span><b>${t.risk}</b><small>高 ${t.severity.high} · 中 ${t.severity.medium} · 关注 ${t.severity.watch} · ${delta(t.risk, t.risk_prev)}</small></div>
      <div class="kpi opp"><span>机会信号</span><b>${t.opportunity}</b><small>${delta(t.opportunity, t.opportunity_prev)}</small></div>
      <div class="kpi"><span>涉中资事件</span><b>${t.china_related}</b><small>风险与机会合计 · 多信源确认 ${t.multi_source} 个</small></div>
      <div class="kpi ${pending ? 'amber' : ''}"><span>在管项目</span><b>${d.projects.length}</b><small>${pending ? `${pending} 条关系待核实` : '没有待核实的关系'}</small></div>
    </div>

    <section class="card viz-root">
      <div class="section-head"><h2>风险与机会走势</h2><span class="muted">${STEP[days]}统计事件发生日期；悬停或用 Tab 键查看数值</span></div>
      ${legend(SERIES)}
      <div class="viz-box" id="trendChart"></div>
      <details><summary class="muted small">查看数据表</summary><div class="table-wrap"><table>
        <thead><tr><th>时间</th><th>风险事件</th><th>机会信号</th></tr></thead>
        <tbody>${[...d.series].reverse().map((b) => html`<tr><td class="mono small">${b.range}</td>
          <td class="num">${b.risk}</td><td class="num">${b.opportunity}</td></tr>`)}</tbody></table></div></details>
    </section>

    <details class="card flat country-analysis"><summary>查看风险构成、产业与热点</summary><div class="grid-2 align-start">
      <section class="card viz-root"><div class="section-head"><h2>风险构成</h2><span class="muted">一个事件可以有多个风险标签</span></div>
        ${barList(d.risk_tags.map(([k, n]) => [zh('risk_tags', k), n]), 'risk')}</section>
      <section class="card"><div class="section-head"><h2>重点产业</h2><span class="muted">6 大优势产业，按事件计数</span></div>
        ${focusTable(d)}</section>
      <section class="card"><div class="section-head"><h2>热点地点</h2></div>${chips(d.places)}</section>
      <section class="card"><div class="section-head"><h2>相关机构</h2></div>${chips(d.organizations)}</section>
    </div></details>

    <section><div class="section-head"><h2>在管项目</h2><span class="muted">只统计当前（30 天内）事件形成的关系</span></div>
      ${d.projects.length ? listPreview(d.projects, (items) => html`<div class="list">${items.map((x) => html`<article class="item ${x.direct ? 'red' : x.pending ? 'amber' : ''}">
        <div class="meta"><b>${x.code}</b><span>${x.name}</span><span>${industry(x.industry)} · ${zh('project_status', x.status)}</span></div>
        <div class="badges">${x.direct ? badge(`已核实直接影响 ${x.direct}`, 'red') : ''}${x.pending ? badge(`待核实 ${x.pending}`, 'amber') : ''}${x.indirect ? badge(`间接关联 ${x.indirect}`, 'blue') : ''}
          ${x.direct || x.pending || x.indirect ? '' : html`<span class="muted small">暂无当前关系</span>`}</div>
        <div class="actions"><a class="btn sm" href="#/monitor">项目风险监控</a>${x.pending ? html`<a class="btn sm primary" href="#/verify">去核验</a>` : ''}</div>
      </article>`)}</div>`, { label: '查看更多在管项目' })
      : html`<div class="card flat">${empty('这个国家还没有在管项目', '在「我的项目」登记后，这里会显示项目敞口和待核实的关系。', { href: '#/projects', label: '去登记项目' })}</div>`}
    </section>

    ${d.china_events.length ? html`<section><div class="section-head"><h2>涉中资动态</h2><span class="muted">报道里涉及中国企业、中国公民或中国资金的事件</span></div>
      ${listPreview(d.china_events, events, { label: '查看更多涉中资动态' })}</section>` : ''}

    ${lists.length === 2 ? html`<div class="grid-2 align-start">${lists}</div>`
    : lists.length === 1 ? lists[0]
      : html`<div class="card flat"><p class="muted">这段时间没有采集到${d.name}的风险事件和机会信号。</p></div>`}
    ${lists.length === 1 ? html`<p class="muted small">这段时间没有${d.risks.length ? '机会信号' : '风险事件'}。</p>` : ''}

    ${d.focus ? latestNewsSection() : ''}

    <section class="card"><div class="section-head"><h2>信源覆盖</h2><span class="muted">本国当地媒体；AllAfrica、Africanews 等区域媒体也会报道这个国家</span></div>
      ${d.sources.length ? html`<div class="chips">${d.sources.map((s) => html`<span class="chip">${s.name}
          ${!s.enabled ? badge('已停用') : s.last_status === 'error' ? badge('采集异常', 'amber') : ''}</span>`)}</div>`
      : html`<p class="muted">还没有${d.name}的当地信源，只靠区域和国际媒体，容易漏掉地方新闻。${can('operator')
        ? html`可以在 <a href="/team#/sources">运营管理 · 信源管理</a> 添加。` : '可以请运营在运营管理中添加。'}</p>`}
    </section>`);

  loadLatestNews(root.querySelector('[data-latest-news]'), d.country);
  root.querySelector('#followBtn')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      await api('/follows', { method: 'POST', body: { target_type: 'country', target_value: d.country, pref: 'all' } });
      btn.textContent = '已关注';
      toast(`已关注${d.name}，可在「我的关注」里调整`);
    } catch (err) { btn.disabled = false; toast(err.message, 'error'); }
  });
  const draw = () => {
    if (!root.isConnected || root.dataset.route !== 'atlas') return;
    columnChart(root.querySelector('#trendChart'), d.series, SERIES,
      { tick: (b) => b.label, tipTitle: (b) => b.range, integer: true });
  };
  return draw;
}

async function renderSpecialty(root, days, params, route) {
  const projects = route === 'atlas-projects';
  const scope = params.scope === 'focus' ? 'focus' : 'all';
  const d = await api(`/atlas?days=${days}&scope=${scope}`);
  const allRows = projects ? d.countries.filter((c) => c.projects)
    : [...d.countries].sort((a, b) => Number(b.coverage_gap) - Number(a.coverage_gap) ||
      a.local_sources - b.local_sources || b.risk - a.risk || a.name.localeCompare(b.name, 'zh-CN'));
  const gaps = allRows.filter((c) => c.coverage_gap);
  const rows = !projects && params.gaps === '1' ? gaps : allRows;
  const size = 15;
  const page = Math.min(pageNumber(params.page), Math.max(1, Math.ceil(rows.length / size)));
  const visible = rows.slice((page - 1) * size, page * size);
  mount(root, html`
    <div class="page-head"><div><h1>${projects ? '在管项目敞口' : '信源覆盖'}</h1>
      <p>${projects ? '按项目所在国家查看风险热度、待核实关系和国别动态。' : '查看各国已启用的当地信源，优先补足有项目或有动态的国家。'}</p></div></div>
    ${windowTabs(days)}
    <div class="kpis">
      ${projects ? html`<div class="kpi brand"><span>涉及国家</span><b>${rows.length}</b></div>
        <div class="kpi"><span>在管项目</span><b>${rows.reduce((sum, row) => sum + row.projects, 0)}</b></div>
        <div class="kpi amber"><span>待核实关系</span><b>${rows.reduce((sum, row) => sum + row.pending, 0)}</b></div>`
      : html`<div class="kpi brand"><span>有当地信源</span><b>${allRows.filter((c) => c.local_sources > 0).length}</b></div>
        <div class="kpi amber"><span>优先补齐</span><b>${gaps.length}</b><small>有项目或动态，但没有当地信源</small></div>
        <div class="kpi"><span>统计国家</span><b>${allRows.length}</b></div>`}
    </div>
    <div class="filters" aria-label="筛选">
      <button class="btn sm ${scope === 'all' ? 'primary' : ''}" data-scope="all" aria-pressed="${scope === 'all'}">全部国家</button>
      <button class="btn sm ${scope === 'focus' ? 'primary' : ''}" data-scope="focus" aria-pressed="${scope === 'focus'}">湖南重点国</button>
      ${!projects ? html`<button class="btn sm ${params.gaps === '1' ? 'primary' : ''}" id="coverageGaps" aria-pressed="${params.gaps === '1'}">只看信源缺口</button>` : ''}
    </div>
    <section class="card flat" style="padding:0">${rows.length ? html`<div class="table-wrap"><table>
      <thead><tr><th>国家</th><th>在管项目</th><th>${projects ? '风险热度' : '当地信源'}</th>
      <th>${projects ? '待核实关系' : '覆盖状态'}</th><th>风险事件</th></tr></thead>
      <tbody>${visible.map((c) => html`<tr>
        <td><a href="#/atlas?c=${c.country}&days=${days}">${c.name}</a></td><td>${c.projects}</td>
        <td>${projects ? heatBadge(c.heat) : c.local_sources}</td>
        <td>${projects ? c.pending : c.coverage_gap ? badge('待补当地信源', 'amber') : c.local_sources ? '已有信源' : '暂无当地信源'}</td>
        <td>${c.risk}</td></tr>`)}</tbody></table></div>${pageLinks(route, params, page, size, rows.length)}`
    : empty(projects ? '当前范围内没有在管项目' : '当前范围内没有符合条件的国家', '可以切换查看范围。')}</section>`);
  root.querySelectorAll('[data-scope]').forEach((button) => button.addEventListener('click',
    () => { const { page, ...filters } = params; navigate(route, { ...filters, scope: button.dataset.scope, days }); }));
  root.querySelector('#coverageGaps')?.addEventListener('click', () => {
    const { page, ...filters } = params;
    const next = { ...filters, days };
    if (params.gaps === '1') delete next.gaps;
    else next.gaps = '1';
    navigate(route, next);
  });
}

export async function render(root, params) {
  const route = root.dataset.route;
  const days = WINDOWS.some(([d]) => String(d) === params.days) ? Number(params.days) : 30;
  if (route !== 'atlas') await renderSpecialty(root, days, params, route);
  else if (params.c) {
    const draw = await renderCountry(root, params.c.toUpperCase(), days);
    const content=document.createElement('div');
    while(root.firstChild)content.append(root.firstChild);
    mount(root,html`<div class="guard-atlas-terminal"><nav class="card guard-atlas-directory" aria-label="国家研究目录"><h2>国家研究目录</h2>
      <input type="search" aria-label="搜索国家名称或代码" placeholder="国家或代码" data-country-search />
      <p hidden data-no-country role="status">没有匹配的国家</p>
      ${Object.entries(state.meta.countries).sort((a,b)=>a[1].localeCompare(b[1],'zh')).map(([iso,name])=>html`<a data-iso="${iso}" href="#/atlas?c=${iso}&days=${days}" aria-current="${iso===params.c.toUpperCase()?'page':'false'}">${name}</a>`)}</nav><section data-atlas-content></section></div>`);
    root.querySelector('[data-atlas-content]').append(content);
    const directory = root.querySelector('.guard-atlas-directory');
    const links = [...directory.querySelectorAll('[data-iso]')];
    directory.querySelector('[data-country-search]').addEventListener('input', event => {
      const key = event.target.value.trim().toUpperCase();
      for (const link of links) link.hidden = !(link.textContent + link.dataset.iso).toUpperCase().includes(key);
      directory.querySelector('[data-no-country]').hidden = links.some(link => !link.hidden);
    });
    // Measure the trend only after the country directory takes its grid column.
    draw();
    redrawOnResize(draw);
  }
  else await renderOverview(root, days, params);
  root.querySelectorAll('[data-days]').forEach((b) => b.addEventListener('click',
    () => { const { page, ...filters } = params; navigate(route, { ...filters, days: b.dataset.days }); }));
}
