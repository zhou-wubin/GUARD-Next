// Guard Radar 机会雷达：招标、政策利好、资金合作等机会信号，按与在管项目的匹配度排序。
// 匹配只说明「值得看」，机会是否成立仍要人去核实（接近 ≠ 证据）。默认看全部国家。
import { api, badge, can, openDrawer, safeUrl, toast, country, dataBadge, empty, fmtDate, html, industry, mount, navigate, options, raw, state, zh } from '../app.js';
import { listPreview, pageLinks, pageNumber } from '../lists.js';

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
          <td>${badge(label, variant)}<div class="small muted">${(e.match.reasons || []).join('；')}</div></td>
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
  const filtered = t.shown !== t.all;
  const byCountry = d.by_country.map(([iso, n]) => [country(iso), n]);
  const maxCountry = Math.max(1, ...byCountry.map(([, n]) => n));

  mount(root, html`
    <div class="page-head"><div><h1>${title}</h1><p>${description}
        ${params.country ? '当前国家：' + country(params.country) + '。' : focusOnly ? '当前筛选湖南重点国。' : '当前看全部 54 国。'}</p></div></div>
    <div class="kpis">
      <div class="kpi opp"><span>${matching ? '匹配机会' : '机会信号'}</span><b>${t.all}</b><small>${WINDOWS[days]}，覆盖 ${t.countries} 国${matching ? '' : ` · 拓展线索 ${t.all - t.high - t.medium} 条`}</small></div>
      <div class="kpi brand"><span>高匹配</span><b>${t.high}</b><small>同国同行业有在管项目</small></div>
      <div class="kpi blue"><span>可关注</span><b>${t.medium}</b><small>同国或同行业有在管项目</small></div>
      <div class="kpi ${t.due_soon ? 'amber' : ''}"><span>30 天内截止</span><b>${t.due_soon}</b><small>有明确截止日期的 ${t.open_deadlines} 条 · 写明金额的 ${t.with_amount} 条</small></div>
    </div>
    <div class="card flat"><form class="filters" id="filters">
      <input name="q" type="search" maxlength="200" value="${keyword}" aria-label="搜索当前机会列表" placeholder="搜索项目、采购方或关键词" />
      <button type="submit" class="btn">搜索</button>
      <a class="btn ghost" href="#/${route}">重置筛选</a>
      <select name="days" aria-label="公告时间范围">${options(WINDOWS, days)}</select>
      <select name="country" aria-label="国家">${options(m.countries, params.country, { blank: '全部国家' })}</select>
      <select name="industry" aria-label="行业">${options(m.industries, params.industry, { blank: '全部行业' })}</select>
      <select name="type" aria-label="机会类型">${options(m.opportunity_types, params.type, { blank: '全部机会类型' })}</select>
      <select name="stage" aria-label="阶段">${options(m.opportunity_stages, params.stage, { blank: '全部阶段' })}</select>
      <label class="inline-check"><input type="checkbox" name="focus" value="1" ${focusOnly ? raw('checked') : ''} ${params.country ? raw('disabled') : ''} />只看湖南重点国</label>
      ${!matching ? html`<label class="inline-check"><input type="checkbox" name="mine" value="1" ${params.mine === '1' ? raw('checked') : ''} />只看与我相关</label>` : ''}
    </form></div>
    <div class="info-note">${d.rule}${keyword ? " · 关键词检索当前时间与范围内的已入库机会；右侧分布随结果变化，上方统计保持原口径。" : ""}</div>

    <div class="radar-layout ${tableMode ? 'guard-radar-wide' : ''}">
      <section>
        <div class="section-head"><h2>${keyword ? `搜索结果 ${items.length} 条` : matching ? `匹配机会 ${items.length} 条` : `共 ${items.length} 条`}</h2>
          <span class="muted">${deadlines ? '按公告截止日排序' : '高匹配在前；同级先看快截止的'}</span></div>
        ${!deadlines ? html`<div class="guard-radar-viewbar" role="group" aria-label="结果视图"><button class="btn sm" type="button" data-layout="table" aria-pressed="${tableMode}">表格</button><button class="btn sm" type="button" data-layout="cards" aria-pressed="${!tableMode}">卡片</button><span class="small muted">每页 ${pageSize} 条</span></div>` : ''}
        ${visible.length ? deadlines ? deadlineGroups(visible) : tableMode ? opportunityTable(visible) : html`<div class="list">${visible.map(card)}</div>`
        : html`<div class="card flat">${empty(deadlines ? '暂无有明确截止日期的有效公告' : '没有符合条件的机会信号',
          keyword ? '试试其他关键词，或重置筛选。' : deadlines || filtered ? '可以扩大公告时间范围或调整国家筛选。' : '可以调整范围，或在运营管理中补充招标和投资新闻信源。')}</div>`}
        ${pageLinks(route, params, page, pageSize, items.length)}
      </section>
      <aside class="radar-side">
        <section class="card viz-root"><div class="section-head"><h2>按国家</h2></div>
          ${listPreview(byCountry, (rows) => barList(rows, maxCountry), { size: 5, label: '查看更多国家' })}</section>
        <section class="card viz-root"><div class="section-head"><h2>按类型</h2></div>
          ${barList(d.by_type.map(([k, n]) => [zh('opportunity_types', k) === 'other' ? '其他' : zh('opportunity_types', k), n]))}</section>
        <section class="card viz-root"><div class="section-head"><h2>按阶段</h2></div>
          ${barList(d.by_stage.map(([k, n]) => [k === 'unknown' ? '报道未写明' : zh('opportunity_stages', k), n]))}</section>
      </aside>
    </div>`);

  root.querySelectorAll('[data-preview]').forEach(button => button.addEventListener('click', async () => {
    button.disabled = true;
    try {
      const e = await api('/events/' + encodeURIComponent(button.dataset.preview));
      if (!button.isConnected) return;
      const d = e.opportunity_detail || {};
      openDrawer(e.title, html`<div class="badges">${dataBadge(e.data_status)}${badge(zh('evidence_levels', e.evidence_level))}</div>
        <p>${e.summary || '暂无摘要，请核对原始资料。'}</p>
        <dl class="kv"><dt>国家</dt><dd>${country(e.country)}</dd><dt>行业</dt><dd>${industry(e.industry)}</dd>
          <dt>采购方</dt><dd>${d.issuer || '未披露'}</dd><dt>金额</dt><dd>${d.amount || '未披露'}</dd>
          <dt>截止</dt><dd>${d.deadline || '未披露'}</dd><dt>核验状态</dt><dd>${({unreviewed:'未核验',confirmed:'已确认',rejected:'已否定'})[e.review_status] || '未知'}</dd></dl>
        <h3>原始信源</h3>
        ${e.articles?.length ? html`<div class="article-list">${e.articles.map(a => html`<a href="${safeUrl(a.url)}" target="_blank" rel="noopener noreferrer">${a.title}<div class="small muted">${a.source} · ${fmtDate(a.published_at)}</div></a>`)}</div>` : html`<p class="muted">暂无原始链接</p>`}
        <p class="small muted">匹配及摘要不是投标资格或真实性保证，请核对原始公告。</p>`,
        {foot: html`<a class="btn" href="#/events?id=${e.id}">完整证据</a>${can('analyst') && e.kind === 'opportunity' && e.review_status !== 'rejected' ? html`<a class="btn primary" href="#/projects?from_event=${e.id}">登记拟投项目</a>` : ''}`});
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

