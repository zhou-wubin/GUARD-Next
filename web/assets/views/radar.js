// Guard Radar 机会雷达：招标、政策利好、资金合作等机会信号，按与在管项目的匹配度排序。
// 匹配只说明「值得看」，机会是否成立仍要人去核实（接近 ≠ 证据）。默认看全部国家。
import { api, badge, can, openDrawer, safeUrl, toast, country, dataBadge, empty, fmtDate, html, industry, mount, navigate, options, raw, state, zh } from '../app.js';
import { pageLinks, pageNumber } from '../lists.js';

const WINDOWS = { 30: '近 30 天', 90: '近 90 天', 365: '近一年' };
const PAGE_SIZE = 8;
const MATCH = { high: ['高匹配', 'brand'], medium: ['可关注', 'blue'], low: ['拓展线索', ''] };

function deadline(d) {
  if (!d.deadline) return '';
  if (d.days_left < 0) return badge(`已于 ${d.deadline} 截止`);
  return badge(`截止 ${d.deadline} · 剩 ${d.days_left} 天`, d.days_left <= 14 ? 'amber' : 'brand');
}

// 机会要素：发起方、金额、阶段、截止日期；报道没写的就不显示
function facts(d) {
  const rows = [['发起方', d.issuer], ['金额', d.amount], ['阶段', d.stage && zh('opportunity_stages', d.stage)]].filter(([, v]) => v);
  if (!rows.length && !d.deadline) return html`<div class="small muted">报道里没写发起方、金额和截止日期，需要人工补充。</div>`;
  return html`<div class="opp-facts">${rows.map(([k, v]) => html`<span><span class="muted">${k}</span> ${v}</span>`)}${deadline(d)}</div>`;
}

function card(e) {
  const [label, variant] = MATCH[e.match.level];
  return html`<article class="item ${e.match.level === 'high' ? 'opp' : ''}">
    <div class="meta">${badge(label, variant)}${badge(zh('opportunity_types', e.opportunity_type) || '机会信号', 'opp')}
      ${e.focus_industry ? badge(state.meta.focus?.industries[e.focus_industry] || '') : ''}
      <span>${(e.countries?.length ? e.countries : [e.country]).map(country).join('、')} · ${industry(e.industry)} · ${fmtDate(e.event_date)}</span>
      ${dataBadge(e.data_status)}</div>
    <h3 class="item-title"><a href="#/events?id=${e.id}">${e.title}</a></h3>
    ${facts(e.detail)}
    ${e.summary ? html`<p class="small muted clamp-2">${e.summary}</p>` : ''}
    <div class="small"><span class="muted">匹配理由：</span>${e.match.reasons.join('；')}</div>
    ${e.match.signals.length ? html`<div class="badges">${e.match.signals.map((s) => badge(s))}</div>` : ''}
    <div class="actions"><button type="button" class="btn sm" data-preview="${e.id}">查看原文与证据</button>
      <a class="btn sm" href="#/atlas?c=${e.country}">${country(e.country)}国别洞察</a></div>
  </article>`;
}

function opportunityTable(items) {
  return html`<div class="guard-radar-table-wrap" tabindex="0" role="region" aria-label="商机结果表格">
    <table class="guard-radar-table">
      <thead><tr><th scope="col">商机 / 公告</th><th scope="col">国家 · 行业</th><th scope="col">采购方 / 金额</th><th scope="col">截止日期</th><th scope="col">匹配度</th><th scope="col">操作</th></tr></thead>
      <tbody>${items.map(e => {
        const [label, variant] = MATCH[e.match.level] || MATCH.low;
        const d = e.detail || {};
        return html`<tr>
          <td><a class="guard-radar-title" href="#/events?id=${e.id}">${e.title}</a>
            <div class="small muted">${fmtDate(e.event_date)} · ${zh('opportunity_types', e.opportunity_type) || '机会信号'} ${dataBadge(e.data_status)}</div></td>
          <td>${(e.countries?.length ? e.countries : [e.country]).map(country).join('、')}<div class="small muted">${industry(e.industry)}</div></td>
          <td>${d.issuer || '未披露'}<div class="small muted">${d.amount || '金额未披露'}</div></td>
          <td>${d.deadline ? deadline(d) : html`<span class="muted">未披露</span>`}</td>
          <td>${badge(label, variant)}<div class="radar-cell-note" title="${(e.match.reasons || []).join('；')}">${(e.match.reasons || []).join('；')}</div></td>
          <td><button type="button" class="btn sm" data-preview="${e.id}">核验详情</button></td>
        </tr>`;
      })}</tbody>
    </table></div>`;
}

function barList(rows, max = Math.max(1, ...rows.map(([, n]) => n))) {
  if (!rows.length) return html`<p class="muted small">没有数据。</p>`;
  return html`<ul class="bar-list">${rows.map(([label, n]) => html`<li><span class="label">${label}</span>
    <span class="track"><span class="bar opp" style="width:${Math.max(2, (n / max) * 100)}%"></span></span><span class="n">${n}</span></li>`)}</ul>`;
}

const VIEWS = {
  radar: ['机会雷达', '招标、政策利好、资金合作等机会信号，按与在管项目的匹配度排序。'],
  'radar-matches': ['项目匹配', '查看与在管项目同国或同行业的机会线索。'],
  'radar-procurement': ['招标采购', '查看已采集的招标、征集、采购公告和授标线索，参与前请核对原公告。'],
  'radar-deadlines': ['截止日历', '按截止日查看仍在期限内、且有明确截止日期的公告。'],
};

function deadlineGroups(items) {
  const groups = Map.groupBy ? Map.groupBy(items, (e) => e.detail.deadline) : items.reduce((map, event) => {
    const date = event.detail.deadline;
    if (!map.has(date)) map.set(date, []);
    map.get(date).push(event);
    return map;
  }, new Map());
  return [...groups].map(([date, rows]) => html`<section class="radar-deadline-group">
    <div class="section-head"><h3><time datetime="${date}">${fmtDate(date)}</time></h3><span class="muted">${rows.length} 条</span></div>
    <div class="list">${rows.map(card)}</div></section>`);
}

export async function render(root, params) {
  const route = root.dataset.route;
  const matching = route === 'radar-matches';
  const deadlines = route === 'radar-deadlines';
  const procurement = route === 'radar-procurement';
  const [title, description] = VIEWS[route];
  const days = Object.hasOwn(WINDOWS, params.days) ? params.days : deadlines ? '365' : '90';
  const scope = params.scope === 'focus' ? 'focus' : 'all';
  const query = new URLSearchParams({ days, scope });
  if (procurement || deadlines) query.set('view', procurement ? 'procurement' : 'deadlines');
  ['country', 'industry', 'type', 'stage'].forEach((k) => params[k] && query.set(k, params[k]));
  if (matching || params.mine === '1') query.set('mine', 'true');
  const keyword = String(params.q || '').trim().slice(0, 200);
  if (keyword) query.set('q', keyword);
  const d = await api('/radar?' + query);
  const t = matching ? {
    all: d.items.length,
    shown: d.items.length,
    high: d.items.filter((e) => e.match.level === 'high').length,
    medium: d.items.filter((e) => e.match.level === 'medium').length,
    countries: d.by_country.length,
    open_deadlines: d.items.filter((e) => e.detail.days_left != null && e.detail.days_left >= 0).length,
    due_soon: d.items.filter((e) => e.detail.days_left != null && e.detail.days_left >= 0 && e.detail.days_left <= 30).length,
    with_amount: d.items.filter((e) => e.detail.amount).length,
  } : d.totals;
  const focusOnly = d.scope === 'focus';
  const items = d.items;
  const tableMode = !deadlines && params.layout !== 'cards';
  const pageSize = tableMode ? 20 : PAGE_SIZE;
  const page = Math.min(pageNumber(params.page), Math.max(1, Math.ceil(items.length / pageSize)));
  const visible = items.slice((page - 1) * pageSize, page * pageSize);
  const m = state.meta;
  // Keep explicit filters across views. Implicit view restrictions stay local.
  function viewLink(view, iso) {
    const filters = new URLSearchParams();
    for (const key of ['days','country','industry','type','stage','scope','mine','layout']) {
      if (params[key]) filters.set(key, params[key]);
    }
    if (keyword) filters.set('q', keyword);
    if (iso) {
      filters.set('country', iso);
      filters.delete('scope');
    }
    return '#/' + view + (filters.size ? '?' + filters : '');
  }
  const filtered = t.shown !== t.all;
  const byCountry = d.by_country.map(([iso, n]) => [country(iso), n]);
  const maxCountry = Math.max(1, ...byCountry.map(([, n]) => n));

  mount(root, html`
    <header class="radar-heading"><div><p class="eyebrow">RADAR / OPPORTUNITY DATABASE</p><h1>${route==='radar'?'商业情报数据库':title}</h1><p>从公告、采购方与关键日期开始，核对证据，再决定下一步。</p></div>
      <div class="radar-heading-actions"><a class="btn" href="${viewLink('radar-deadlines')}">截止日历</a><a class="btn primary" href="${viewLink('radar-matches')}">查看项目匹配 ↗</a></div></header>
    <nav class="radar-tabs" aria-label="商机数据库视图">${Object.entries(VIEWS).map(([key,[label]])=>html`<a href="${viewLink(key)}" aria-current="${key===route?'page':'false'}">${key==='radar'?'全部商机':label}</a>`)}</nav>
    <div class="radar-summary"><span><b>${t.all}</b>机会信号</span><span><b>${t.high}</b>高匹配</span><span><b>${t.due_soon}</b>30 天内截止</span><small>${WINDOWS[days]} · ${focusOnly?'湖南重点国':'全部国家'} · 筛选前统计</small></div>
    <form class="radar-toolbar" id="filters" role="search"><div class="filters">
      <input name="q" type="search" maxlength="200" value="${keyword}" aria-label="搜索商机数据库" placeholder="项目、采购方、国家、行业，空格组合…"/><button type="submit" class="btn primary">搜索</button><a class="btn ghost" href="#/${route}">重置</a>
      <select name="days" aria-label="公告时间范围">${options(WINDOWS,days)}</select>
    </div><div class="radar-filter-options">
      <select name="country" aria-label="国家">${options(m.countries,params.country,{blank:'全部国家'})}</select>
      <select name="industry" aria-label="行业">${options(m.industries,params.industry,{blank:'全部行业'})}</select>
      <select name="type" aria-label="机会类型">${options(m.opportunity_types,params.type,{blank:'全部类型'})}</select>
      <select name="stage" aria-label="阶段">${options(m.opportunity_stages,params.stage,{blank:'全部阶段'})}</select>
      <label class="inline-check"><input type="checkbox" name="focus" value="1" ${focusOnly?raw('checked'):''} ${params.country?raw('disabled'):''}/>湖南重点国</label>
      ${!matching?html`<label class="inline-check"><input type="checkbox" name="mine" value="1" ${params.mine==='1'?raw('checked'):''}/>与我相关</label>`:''}
    </div></form>
    <div class="radar-database"><section class="radar-results">
      <div class="radar-results-head"><h2>${keyword?'检索结果':'商机列表'}<span class="radar-result-count">${items.length} 条</span></h2>
      ${!deadlines?html`<div class="guard-radar-viewbar" role="group" aria-label="结果视图"><button class="btn sm" type="button" data-layout="table" aria-pressed="${tableMode}">表格</button><button class="btn sm" type="button" data-layout="cards" aria-pressed="${!tableMode}">卡片</button></div>`:''}</div>
      ${visible.length?deadlines?deadlineGroups(visible):tableMode?opportunityTable(visible):html`<div class="list">${visible.map(card)}</div>`:html`<div class="card flat">${empty('没有符合条件的商机','可以扩大时间范围、调整国家或重置检索条件。')}</div>`}
      ${pageLinks(route,params,page,pageSize,items.length)}<p class="radar-scope-note">${d.rule} · 未披露的信息保留为空，不作推断。</p>
    </section><aside class="radar-inspector" aria-label="商机详情与来源"><div class="radar-inspector-header">商机详情<span>DETAIL / EVIDENCE</span></div><div class="radar-inspector-body" id="radarInspector" aria-live="polite">
      <div class="radar-inspector-empty"><div class="inspector-symbol" aria-hidden="true">⌕</div><h3>先看线索，再看依据</h3><p>选择一条商机，在这里核对采购方、截止日期和原始公告。资料缺失会直接标明。</p></div>
      <section><h4>当前结果 · 国家分布</h4><div class="radar-mini-distribution">${d.by_country.slice(0,6).map(([iso,n])=>html`<a href="${viewLink(route,iso)}">${country(iso)}<b>${n}</b></a>`)}</div></section>
      <section><h4>机会类型</h4>${barList(d.by_type.map(([key,n])=>[zh('opportunity_types',key),n]))}</section>
      <p>采集与匹配不等于人工核验。参与投标前，请以官方公告的资格、附件与时区为准。</p>
    </div></aside></div>`);

  let evidenceRequest=0;
  root.querySelectorAll('[data-preview]').forEach(button => button.addEventListener('click', async () => {
    const request=++evidenceRequest;
    button.disabled = true;
    try {
      const e = await api('/events/' + encodeURIComponent(button.dataset.preview));
      if (!button.isConnected || request!==evidenceRequest) return;
      const d = e.opportunity_detail || {};
      const body=html`<h3>${e.title}</h3><div class="badges">${dataBadge(e.data_status)}${badge(zh('evidence_levels', e.evidence_level))}</div>
        <p>${e.summary || '暂无摘要，请核对原始资料。'}</p>
        <dl class="kv"><dt>国家</dt><dd>${country(e.country)}</dd><dt>行业</dt><dd>${industry(e.industry)}</dd>
          <dt>采购方</dt><dd>${d.issuer || '未披露'}</dd><dt>金额</dt><dd>${d.amount || '未披露'}</dd>
          <dt>截止</dt><dd>${d.deadline || '未披露'}</dd><dt>核验状态</dt><dd>${({unreviewed:'未核验',confirmed:'已确认',rejected:'已否定'})[e.review_status] || '未知'}</dd></dl>
        <h3>原始信源</h3>
        ${e.articles?.length ? html`<div class="article-list">${e.articles.map(a => html`<a href="${safeUrl(a.url)}" target="_blank" rel="noopener noreferrer">${a.title}<div class="small muted">${a.source} · ${fmtDate(a.published_at)}</div></a>`)}</div>` : html`<p class="muted">暂无原始链接</p>`}
        <p class="small muted">匹配及摘要不是投标资格或真实性保证，请核对原始公告。</p>`;
      const foot=html`<a class="btn" href="#/events?id=${e.id}">完整证据</a>
        <a class="btn" href="#/atlas?c=${e.country}&days=${days}">国别研究</a>
        <a class="btn" href="#/ask?q=${encodeURIComponent(country(e.country)+'的公共采购有哪些法规和资格要求？')}">向 Ask 查询采购法规</a>${can('analyst') && e.kind === 'opportunity' && e.review_status !== 'rejected' ? html`<a class="btn primary" href="#/projects?from_event=${e.id}">转为拟投项目 ↗</a>` : ''}`;
      if(window.matchMedia('(min-width:1281px)').matches){
        root.querySelectorAll('[data-preview]').forEach(item=>item.setAttribute('aria-expanded',String(item===button)));
        mount(root.querySelector('#radarInspector'),html`${body}<div class="actions">${foot}</div>`);
      }else openDrawer(e.title,body,{foot});
    } catch(err) { toast(err.message, 'error'); } finally { button.disabled = false; }
  }));
  root.querySelectorAll('[data-layout]').forEach(button => button.addEventListener('click', () => {
    const next = { ...params, layout: button.dataset.layout };
    delete next.page;
    navigate(route, next);
  }));
  const form = root.querySelector('#filters');
  const apply = () => {
    const next = Object.fromEntries([...new FormData(form)].filter(([k, v]) => v && k !== 'focus'));
    if (next.q) next.q = next.q.trim();
    if (params.layout === 'cards') next.layout = 'cards';
    navigate(route, form.elements.focus.checked && !next.country ? { ...next, scope: 'focus' } : next);
  };
  form.addEventListener('submit', (event) => { event.preventDefault(); apply(); });
  form.addEventListener('change', (event) => { if (event.target.name !== 'q') apply(); });
}

