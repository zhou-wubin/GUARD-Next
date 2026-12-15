import {
  api, badge, country, dataBadge, empty, fmtDate, html, industry, mount, navigate, raw, safeUrl, toast, zh,
} from '../admin.js';

const TABS = [['suggestions', '纠错审核'], ['duplicates', '疑似重复'], ['tools', '合并 / 拆分'], ['recent', '最近人工改判']];
const FIELD_ZH = {
  title: '标题', summary: '摘要', kind: '类型', country: '主要国家', countries: '国家', industry: '行业', segment: '环节',
  subtypes: '矿种 / 作物', risk_tags: '风险标签', opportunity_type: '机会类型', severity: '严重度', locations: '地点',
  organizations: '机构', mechanisms: '影响机制', china_related: '涉中资', event_date: '事件日期', evidence_level: '证据级别',
  review_status: '核验状态', attribution_note: '归因说明',
};
const REVIEW_ZH = { unreviewed: '未核验', confirmed: '已确认', rejected: '已否定' };
const SUG_STATUS = { pending: '待审核', accepted: '已采纳', rejected: '已驳回', all: '全部' };
const eventLink = (id, title) => html`<a href="${safeUrl(`${location.origin}/team#/events?id=${id}`)}" target="_blank" rel="noopener">${title}</a>`;

function fmtValue(field, v) {
  if (v === null || v === undefined || v === '') return '—';
  const list = (arr, f) => (arr.length ? arr.map(f).join('、') : '—');
  switch (field) {
    case 'kind': return v === 'opportunity' ? '机会信号' : '风险事件';
    case 'country': return country(v);
    case 'countries': return list(v, country);
    case 'industry': return industry(v);
    case 'severity': return zh('severity', v);
    case 'risk_tags': return list(v, (t) => zh('risk_tags', t));
    case 'mechanisms': return list(v, (t) => zh('mechanisms', t));
    case 'review_status': return REVIEW_ZH[v] || v;
    case 'evidence_level': return zh('evidence_levels', v);
    case 'china_related': return v ? '是' : '否';
    default: return Array.isArray(v) ? list(v, String) : String(v);
  }
}

// ---------------------------------------------------------------- 纠错审核
async function suggestionsTab(el, params) {
  const status = params.status || 'pending';
  const rows = await api(`/admin/quality/suggestions?status=${status}`);
  mount(el, html`
    <div class="filters"><select id="sugStatus" aria-label="状态">${Object.entries(SUG_STATUS).map(([k, v]) => html`<option value="${k}" ${k === status ? raw('selected') : ''}>${v}</option>`)}</select>
      <span class="muted small">分析师在前台事件详情里提交的纠错建议。采纳后按建议修改标签并锁定，自动打标不再覆盖。</span></div>
    ${rows.length ? html`<div class="list">${rows.map((x) => html`
      <article class="card" data-id="${x.id}">
        <div class="badges">${badge(SUG_STATUS[x.status], x.status === 'pending' ? 'amber' : x.status === 'accepted' ? 'brand' : '')}
          <span class="muted small">${x.username} · ${fmtDate(x.created_at, true)}</span></div>
        <h3 style="margin:6px 0">${eventLink(x.event_id, x.event_title)}</h3>
        <p class="small"><b>理由：</b>${x.reason}</p>
        <div class="table-wrap"><table style="margin-top:8px"><thead><tr><th>字段</th><th>当前</th><th>建议改为</th></tr></thead>
          <tbody>${Object.entries(x.changes).map(([f, v]) => html`<tr><td>${FIELD_ZH[f] || f}</td>
            <td class="muted">${fmtValue(f, x.current[f])}</td><td><b>${fmtValue(f, v)}</b></td></tr>`)}</tbody></table></div>
        ${x.status === 'pending' ? html`<div class="term-add" style="margin-top:10px"><input placeholder="审核意见（可选，驳回时建议写明原因）" data-note />
            <button class="btn sm primary" type="button" data-accept>采纳</button><button class="btn sm danger" type="button" data-reject>驳回</button></div>`
          : html`<p class="small muted" style="margin-top:8px">${x.reviewer} 于 ${fmtDate(x.reviewed_at, true)} ${SUG_STATUS[x.status]}${x.review_note ? `：${x.review_note}` : ''}</p>`}
      </article>`)}</div>`
    : html`<div class="card flat">${empty('没有' + SUG_STATUS[status] + '的纠错建议', '分析师在前台事件详情里点「提交纠错建议」后会出现在这里。')}</div>`}`);
  el.querySelector('#sugStatus').addEventListener('change', (e) => navigate('quality', { tab: 'suggestions', status: e.target.value }));
  el.querySelectorAll('[data-accept], [data-reject]').forEach((b) => b.addEventListener('click', async () => {
    const card = b.closest('[data-id]');
    const accept = b.hasAttribute('data-accept');
    try {
      const res = await api(`/admin/quality/suggestions/${card.dataset.id}/${accept ? 'accept' : 'reject'}`,
        { method: 'POST', body: { note: card.querySelector('[data-note]').value } });
      toast(accept ? `已采纳${res.new_alerts ? `，新生成 ${res.new_alerts} 条提醒` : ''}` : '已驳回');
      suggestionsTab(el, params);
    } catch (err) { toast(err.message, 'error'); }
  }));
}

// ---------------------------------------------------------------- 疑似重复
const eventBrief = (e) => html`<div><div class="title">${eventLink(e.id, e.title)}</div>
  <div class="small muted">${fmtDate(e.event_date)} · ${(e.countries || [e.country]).map(country).join('、')} · ${e.article_count} 篇报道 · ${e.source_count} 个信源 ${dataBadge(e.data_status)}</div></div>`;

async function duplicatesTab(el) {
  const pairs = await api('/admin/quality/duplicates?days=30');
  mount(el, html`
    <p class="muted small">近 30 天里标题相似、日期相近、类型相同却没有合在一起的事件。确认是同一件事就合并；默认并入报道多的一方，人工核验过的样例优先保留。</p>
    ${pairs.length ? html`<div class="list">${pairs.map((p, i) => html`
      <article class="card" data-i="${i}"><div class="badges"><span class="badge blue">标题相似度 ${p.score}</span></div>
        <div class="grid-2" style="margin-top:8px">${eventBrief(p.a)}${eventBrief(p.b)}</div>
        <div style="margin-top:10px"><button class="btn sm primary" type="button" data-merge="${i}">确认是同一件事，合并</button></div>
      </article>`)}</div>`
    : html`<div class="card flat">${empty('没有疑似重复的事件', '聚类规则已经把相似的报道合在一起了。')}</div>`}`);
  el.querySelectorAll('[data-merge]').forEach((b) => b.addEventListener('click', async () => {
    const { a, b: other } = pairs[Number(b.dataset.merge)];
    const pick = (x, y) => (x.data_status !== 'live' && y.data_status === 'live') || (x.data_status === y.data_status && x.article_count >= y.article_count);
    const [target, source] = pick(a, other) ? [a, other] : [other, a];
    if (!confirm(`把「${source.title}」并入「${target.title}」？报道、项目关系和提醒都会转过去，合并后的事件锁定标签。`)) return;
    try {
      await api('/admin/quality/merge', { method: 'POST', body: { target_id: target.id, source_ids: [source.id] } });
      toast('已合并');
      duplicatesTab(el);
    } catch (err) { toast(err.message, 'error'); }
  }));
}

// ---------------------------------------------------------------- 合并 / 拆分
async function searchEvents(q) {
  const res = await api(`/events?limit=20${q ? `&q=${encodeURIComponent(q)}` : ''}`);
  return res.items;
}

async function toolsTab(el, params) {
  mount(el, html`
    <p class="muted small">先找到一个事件：可以把选中的报道拆出去组成新事件，也可以把别的事件并进来。操作后两边的标签都会锁定，「重新打标」不会再拆回去或合回去。</p>
    <div class="filters"><input id="evSearch" placeholder="按标题或摘要搜索事件" style="max-width:360px" value="${params.q || ''}" /><button class="btn" id="evSearchBtn" type="button">搜索</button></div>
    <div class="grid-2" style="align-items:start"><div class="list" id="evResults"></div><div id="evDetail"></div></div>`);
  const results = el.querySelector('#evResults');
  const run = async () => {
    const items = await searchEvents(el.querySelector('#evSearch').value.trim());
    mount(results, items.length ? html`${items.map((e) => html`<button type="button" class="item" style="text-align:left" data-pick="${e.id}">
        <span class="title">${e.title}</span><span class="small muted">${fmtDate(e.event_date)} · ${country(e.country)} · ${e.article_count} 篇报道</span></button>`)}`
      : html`<p class="muted small">没有找到。</p>`);
    results.querySelectorAll('[data-pick]').forEach((b) => b.addEventListener('click', () => showEvent(el, Number(b.dataset.pick))));
  };
  el.querySelector('#evSearchBtn').addEventListener('click', run);
  el.querySelector('#evSearch').addEventListener('keydown', (e) => { if (e.key === 'Enter') run(); });
  await run();
  if (params.id) showEvent(el, Number(params.id));
}

async function showEvent(el, id) {
  const e = await api(`/events/${id}`);
  const box = el.querySelector('#evDetail');
  mount(box, html`<article class="card"><div class="badges">${dataBadge(e.data_status)}${e.labels_locked ? html`<span class="badge">标签已锁定</span>` : ''}</div>
    <h3 style="margin:6px 0">${eventLink(e.id, e.title)}</h3>
    <p class="small muted">${fmtDate(e.event_date)} · ${(e.countries || []).map(country).join('、')} · ${e.article_count} 篇报道</p>
    <h4 style="margin:12px 0 6px">拆分：勾选要拆出去的报道</h4>
    ${e.articles.length > 1 ? html`<div class="check-grid" style="display:grid;gap:6px">${e.articles.map((a) => html`<label style="white-space:normal;align-items:flex-start">
        <input type="checkbox" value="${a.id}" data-art /><span>${a.title}<br><span class="small muted">${a.source} · ${fmtDate(a.published_at, true)}</span></span></label>`)}</div>
      <div style="margin-top:8px"><button class="btn sm" type="button" id="splitBtn">拆出为新事件</button></div>`
    : html`<p class="small muted">只有 ${e.articles.length} 篇报道，不能再拆。</p>`}
    <h4 style="margin:16px 0 6px">合并：把其他事件并入这里</h4>
    <div class="term-add"><input id="mergeSearch" placeholder="搜索要并入的事件" /><button class="btn sm" type="button" id="mergeFind">查找</button></div>
    <div class="list" id="mergeResults" style="margin-top:8px"></div></article>`);
  box.querySelector('#splitBtn')?.addEventListener('click', async () => {
    const ids = [...box.querySelectorAll('[data-art]:checked')].map((x) => Number(x.value));
    if (!ids.length) { toast('请先勾选要拆出去的报道', 'error'); return; }
    try {
      const res = await api('/admin/quality/split', { method: 'POST', body: { event_id: e.id, article_ids: ids } });
      toast(`已拆出新事件「${res.title}」`);
      showEvent(el, e.id);
    } catch (err) { toast(err.message, 'error'); }
  });
  const find = async () => {
    const items = (await searchEvents(box.querySelector('#mergeSearch').value.trim())).filter((x) => x.id !== e.id && x.kind === e.kind);
    mount(box.querySelector('#mergeResults'), items.length ? html`${items.map((x) => html`<div class="item" style="grid-template-columns:1fr auto;align-items:center">
        <span><span class="title">${x.title}</span><br><span class="small muted">${fmtDate(x.event_date)} · ${country(x.country)} · ${x.article_count} 篇</span></span>
        <button class="btn sm primary" type="button" data-merge="${x.id}">并入这里</button></div>`)}` : html`<p class="muted small">没有可以并入的同类事件。</p>`);
    box.querySelectorAll('[data-merge]').forEach((b) => b.addEventListener('click', async () => {
      if (!confirm('把这个事件并入当前事件？报道、项目关系和提醒都会转过来。')) return;
      try {
        await api('/admin/quality/merge', { method: 'POST', body: { target_id: e.id, source_ids: [Number(b.dataset.merge)] } });
        toast('已合并');
        showEvent(el, e.id);
      } catch (err) { toast(err.message, 'error'); }
    }));
  };
  box.querySelector('#mergeFind').addEventListener('click', find);
}

// ---------------------------------------------------------------- 最近人工改判
async function recentTab(el) {
  const rows = await api('/admin/quality/recent?limit=50');
  mount(el, html`<p class="muted small">人工修正标签、采纳 / 驳回纠错、合并拆分、核验关系的记录。可以从这里看出规则和大模型最常错在哪里，再去调整词典和提示词。</p>
    ${rows.length ? html`<div class="card flat" style="padding:0"><div class="table-wrap"><table>
      <thead><tr><th>时间</th><th>操作人</th><th>操作</th><th>内容</th></tr></thead>
      <tbody>${rows.map((r) => html`<tr><td class="mono small">${fmtDate(r.at, true)}</td><td>${r.username}</td>
        <td>${r.action_zh}</td><td class="small">${r.summary}</td></tr>`)}</tbody></table></div></div>`
    : html`<div class="card flat">${empty('还没有人工改判记录', '核验项目关系、修正标签或审核纠错之后会出现在这里。')}</div>`}`);
}

export async function render(root, params) {
  const tab = TABS.some(([k]) => k === params.tab) ? params.tab : 'suggestions';
  const summary = await api('/admin/quality/summary');
  const counts = { suggestions: summary.pending_suggestions, duplicates: summary.duplicates };
  mount(root, html`
    <div class="page-head"><div><h1>数据质量</h1><p>审核纠错建议、处理重复或合错的事件，回看人工改判。人工处理过的事件锁定标签，自动打标不再覆盖。</p></div></div>
    <div class="tabs" role="tablist">${TABS.map(([k, label]) => html`<button type="button" role="tab" data-tab="${k}" class="${k === tab ? 'active' : ''}"
      aria-selected="${k === tab}">${label}${counts[k] ? html` <span class="badge amber">${counts[k]}</span>` : ''}</button>`)}</div>
    <section id="tabBody"></section>`);
  root.querySelectorAll('[data-tab]').forEach((b) => b.addEventListener('click', () => navigate('quality', { tab: b.dataset.tab })));
  const body = root.querySelector('#tabBody');
  await ({ suggestions: suggestionsTab, duplicates: duplicatesTab, tools: toolsTab, recent: recentTab })[tab](body, params);
}

