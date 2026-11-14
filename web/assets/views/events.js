import {
  api, badge, can, closeDrawer, country, dataBadge, empty, evidenceBadge, fmtDate, freshBadge, html, industry, mount, navigate,
  openDrawer, options, raw, safeUrl, segment, sevBadge, state, tierBadge, toast, zh,
} from '../app.js';
import { pageLinks, pageNumber } from '../lists.js';

const PAGE_SIZE = 20;
const FILTERS = ['country', 'industry', 'tag', 'kind', 'freshness', 'review', 'q'];
const SUG_STATUS = { pending: '待审核', accepted: '已采纳', rejected: '已驳回' };

function filterBar(p) {
  const m = state.meta;
  return html`<form class="filters" id="filters">
    <select name="country" aria-label="国家">${options(m.countries, p.country, { blank: '全部国家' })}</select>
    <select name="industry" aria-label="行业">${options(m.industries, p.industry, { blank: '全部行业' })}</select>
    <select name="tag" aria-label="风险标签">${options(m.risk_tags, p.tag, { blank: '全部风险标签' })}</select>
    <select name="kind" aria-label="类型">${options({ risk: '风险事件', opportunity: '机会信号' }, p.kind, { blank: '风险 + 机会' })}</select>
    <select name="freshness" aria-label="新鲜度">${options({ current: '当前（30 天内）', history: '历史背景' }, p.freshness, { blank: '全部时间' })}</select>
    <select name="review" aria-label="核验状态">${options({ unreviewed: '未核验', confirmed: '已确认', rejected: '已否定' }, p.review, { blank: '全部核验状态' })}</select>
    <input name="q" placeholder="关键词" value="${p.q || ''}" aria-label="关键词" />
  </form>`;
}

function row(e) {
  return html`<tr class="clickable" data-id="${e.id}" tabindex="0">
    <td class="mono small">${fmtDate(e.event_date)}</td>
    <td><div class="title">${e.title}</div>
      <div class="badges" style="margin-top:4px">${freshBadge(e.freshness)}${dataBadge(e.data_status)}${e.china_related ? html`<span class="badge">涉中资</span>` : ''}
        ${(e.risk_tags || []).map((t) => html`<span class="badge">${zh('risk_tags', t)}</span>`)}</div></td>
    <td>${country(e.country)}</td>
    <td>${industry(e.industry)}</td>
    <td>${sevBadge(e.severity, e.kind)}</td>
    <td>${evidenceBadge(e.evidence_level)}</td>
    <td class="num">${e.source_count}</td>
  </tr>`;
}

export async function render(root, params) {
  const query = new URLSearchParams(Object.entries(params).filter(([k, v]) => FILTERS.includes(k) && v));
  let page = Math.min(pageNumber(params.page), Math.floor(Number.MAX_SAFE_INTEGER / PAGE_SIZE));
  query.set('limit', PAGE_SIZE);
  query.set('offset', (page - 1) * PAGE_SIZE);
  let data = await api('/events?' + query);
  const lastPage = Math.max(1, Math.ceil(data.total / PAGE_SIZE));
  if (page > lastPage) {
    page = lastPage;
    query.set('offset', (page - 1) * PAGE_SIZE);
    data = await api('/events?' + query);
  }
  mount(root, html`
    <div class="page-head"><div><h1>风险事件库</h1><p>事件级证据、归因边界与经营影响统一查看；每个事件可追溯到原文</p></div></div>
    <div class="card flat">${filterBar(params)}</div>
    <div class="card flat" style="padding:0">
      ${data.items.length ? html`<div class="table-wrap"><table>
        <thead><tr><th>日期</th><th>事件</th><th>国家</th><th>行业</th><th>等级</th><th>证据级别</th><th>信源</th></tr></thead>
        <tbody>${data.items.map(row)}</tbody></table></div>
        ${data.total > PAGE_SIZE ? pageLinks('events', params, page, PAGE_SIZE, data.total)
          : html`<p class="small muted" style="padding:10px 14px">共 ${data.total} 个事件</p>`}`
      : empty('没有符合条件的事件', '试试调整筛选条件。')}
    </div>`);

  const form = root.querySelector('#filters');
  const apply = () => {
    const next = Object.fromEntries([...new FormData(form)].filter(([, v]) => v));
    navigate('events', next);
  };
  form.addEventListener('change', apply);
  form.addEventListener('submit', (e) => { e.preventDefault(); apply(); });
  root.querySelectorAll('tr[data-id]').forEach((tr) => {
    const open = () => openEvent(tr.dataset.id, params);
    tr.addEventListener('click', open);
    tr.addEventListener('keydown', (e) => { if (e.key === 'Enter') open(); });
  });
  if (params.id) openEvent(params.id, params);
}

function labelForm(e, suggest = false) {
  const m = state.meta;
  const checks = (name, map, values) => html`<div class="check-grid">${Object.entries(map).map(([k, v]) => html`
    <label><input type="checkbox" name="${name}" value="${k}" ${values.includes(k) ? raw('checked') : ''} />${typeof v === 'object' ? v.zh : v}</label>`)}</div>`;
  return html`<form class="form" id="labelForm">
    <div class="info-note">${suggest ? '把标签改成你认为正确的样子并写明理由，提交后由运营审核，采纳后才会生效。'
      : `修正后标签会被锁定，之后的自动打标不再覆盖。${e.labels_locked ? ' 当前标签已锁定。' : ''}`}</div>
    <label class="field"><span>标题</span><input name="title" value="${e.title}" /></label>
    <label class="field"><span>摘要</span><textarea name="summary">${e.summary}</textarea></label>
    <div class="row-3">
      <label class="field"><span>类型</span><select name="kind">${options({ risk: '风险事件', opportunity: '机会信号' }, e.kind)}</select></label>
      <label class="field"><span>主要国家</span><select name="country">${options(m.countries, e.country, { blank: '—' })}</select></label>
      <label class="field"><span>事件日期</span><input type="date" name="event_date" value="${e.event_date}" /></label>
    </div>
    <div class="row-3">
      <label class="field"><span>行业</span><select name="industry">${options(m.industries, e.industry)}</select></label>
      <label class="field"><span>严重度</span><select name="severity">${options(m.severity, e.severity)}</select></label>
      <label class="field"><span>${suggest ? '核验状态（与业务无关可选「已否定」）' : '核验状态'}</span><select name="review_status">${options({ unreviewed: '未核验', confirmed: '已确认', rejected: '已否定' }, e.review_status)}</select></label>
    </div>
    <div class="field"><span>风险标签</span>${checks('risk_tags', m.risk_tags, e.risk_tags || [])}</div>
    <div class="field"><span>影响机制</span>${checks('mechanisms', m.mechanisms, e.mechanisms || [])}</div>
    <label class="field"><span>地点（逗号分隔，用于聚类与匹配）</span><input name="locations" value="${(e.locations || []).join(', ')}" /></label>
    <label class="field"><span>机构 / 企业（逗号分隔）</span><input name="organizations" value="${(e.organizations || []).join(', ')}" /></label>
    <label class="field"><span>归因说明</span><textarea name="attribution_note" placeholder="谁指认、是否证实">${e.attribution_note}</textarea></label>
    ${suggest ? html`<label class="field"><span>纠错理由（必填）</span><textarea name="reason" required placeholder="例如：报道写的是坦桑尼亚的矿区，不是刚果（金）；风险标签漏了「政策监管」"></textarea></label>` : ''}
    <div><button class="btn primary" type="submit">${suggest ? '提交纠错建议' : '保存修正'}</button></div>
  </form>`;
}

async function openEvent(id, params) {
  let e;
  try { e = await api(`/events/${id}`); } catch (err) { toast(err.message, 'error'); return; }
  const body = html`
    ${can('analyst') && e.kind === 'risk' && e.review_status !== 'rejected' ? html`<div class="actions"><a class="btn primary" href="#/assess?event_id=${e.id}">研判对我的项目影响</a></div>` : ''}
    ${e.summary ? html`<p>${e.summary}</p>` : ''}
    <dl class="kv">
      <dt>事件日期</dt><dd>${fmtDate(e.event_date)}${e.last_development_at !== e.event_date ? ` · 最近新事态 ${fmtDate(e.last_development_at)}` : ''}</dd>
      <dt>国家</dt><dd>${(e.countries || []).map(country).join('、') || '—'}</dd>
      <dt>行业</dt><dd>${industry(e.industry)}${e.segment ? ' · ' + segment(e.industry, e.segment) : ''}</dd>
      ${e.kind === 'opportunity' ? html`<dt>机会类型</dt><dd>${zh('opportunity_types', e.opportunity_type) || '—'}</dd>
      ${e.opportunity_detail ? html`<dt>发起方</dt><dd>${e.opportunity_detail.issuer || '报道未写明'}</dd>
        <dt>金额</dt><dd>${e.opportunity_detail.amount || '报道未写明'}</dd>
        <dt>截止日期</dt><dd>${e.opportunity_detail.deadline ? `${e.opportunity_detail.deadline}${e.opportunity_detail.days_left < 0 ? '（已截止）' : `（剩 ${e.opportunity_detail.days_left} 天）`}` : '报道未写明'}</dd>
        <dt>阶段</dt><dd>${zh('opportunity_stages', e.opportunity_detail.stage) || '报道未写明'}</dd>` : ''}`
      : html`<dt>风险标签</dt><dd>${(e.risk_tags || []).map((t) => zh('risk_tags', t)).join('、') || '—'}</dd>`}
      <dt>地点</dt><dd>${(e.locations || []).map((l) => state.meta.places[l] || l).join('、') || '—'}</dd>
      <dt>机构</dt><dd>${(e.organizations || []).join('、') || '—'}</dd>
      <dt>证据</dt><dd>${zh('evidence_levels', e.evidence_level)} · ${e.source_count} 个独立信源 · ${e.article_count} 篇报道</dd>
    </dl>
    ${e.attribution_note ? html`<div class="rule-note"><b>归因边界：</b>${e.attribution_note}</div>` : ''}
    ${e.evidence_note ? html`<div class="info-note">${e.evidence_note}</div>` : ''}
    <section><h3 style="margin-bottom:8px">关联项目</h3>
      ${e.relations.length ? html`<div class="list">${e.relations.map((r) => html`<div class="item">
        <div class="meta">${tierBadge(r.tier)}<span>${r.project.code} ${r.project.name}</span>
          ${can('analyst') && e.kind === 'risk' && e.review_status !== 'rejected' ? html`<a href="#/assess?event_id=${e.id}&project_id=${r.project.id}">发起研判 →</a>` : ''}</div>
        <div class="small muted">${(r.basis || []).map((b) => b.detail).join('；')}</div></div>`)}</div>`
      : html`<p class="small muted">没有命中任何项目。</p>`}</section>
    <section><h3 style="margin-bottom:8px">报道来源</h3>
      ${e.articles.length ? html`<div class="article-list">${e.articles.map((a) => html`
        <a href="${safeUrl(a.url)}" target="_blank" rel="noopener noreferrer">
          <div>${a.title}</div><div class="small muted">${a.source} · ${fmtDate(a.published_at, true)} · ${a.language || '—'}${a.labeler === 'llm' ? ' · 大模型标注' : ''}</div></a>`)}</div>`
      : html`<p class="small muted">${e.data_status === 'verified_sample' ? '样例来自原型核验材料，未附原文链接。' : '暂无报道。'}</p>`}</section>
    ${e.suggestions?.length ? html`<section><h3 style="margin-bottom:8px">纠错建议</h3><div class="list">${e.suggestions.map((x) => html`
      <div class="item"><div class="meta">${badge(SUG_STATUS[x.status], x.status === 'pending' ? 'amber' : x.status === 'accepted' ? 'brand' : '')}
        <span>${x.username} · ${fmtDate(x.created_at, true)}</span></div><div class="small">${x.reason}</div>
        ${x.review_note ? html`<div class="small muted">审核意见：${x.review_note}</div>` : ''}</div>`)}</div></section>` : ''}
    ${can('operator') ? html`<section><h3 style="margin-bottom:8px">修正标签</h3>${labelForm(e)}</section>`
      : can('analyst') ? html`<details class="card flat"><summary><b>标签不对？提交纠错建议</b></summary><div style="margin-top:12px">${labelForm(e, true)}</div></details>`
        : html`<div class="info-note">发现标签有误？请联系分析师或运营处理。</div>`}`;
  const el = openDrawer(e.title, body, {
    subtitle: html`${sevBadge(e.severity, e.kind)}${evidenceBadge(e.evidence_level)}${freshBadge(e.freshness)}${dataBadge(e.data_status)}`,
  });
  el.querySelector('#labelForm')?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target);
    const list = (name) => String(f.get(name) || '').split(/[,，]/).map((s) => s.trim()).filter(Boolean);
    const patch = {
      title: f.get('title'), summary: f.get('summary'), kind: f.get('kind'), country: f.get('country') || '',
      event_date: f.get('event_date'), industry: f.get('industry'), severity: f.get('severity'),
      review_status: f.get('review_status'), risk_tags: f.getAll('risk_tags'), mechanisms: f.getAll('mechanisms'),
      locations: list('locations'), organizations: list('organizations'), attribution_note: f.get('attribution_note'),
    };
    if (patch.country && !e.countries.includes(patch.country)) patch.countries = [patch.country, ...e.countries];
    if (!can('operator')) {
      try {
        await api(`/events/${e.id}/suggestions`, { method: 'POST', body: { changes: patch, reason: f.get('reason') || '' } });
        toast('已提交，等待运营审核');
        closeDrawer();
      } catch (err) { toast(err.message, 'error'); }
      return;
    }
    try {
      const res = await api(`/events/${e.id}`, { method: 'PATCH', body: patch });
      toast(`已保存${res.new_alerts ? `，新生成 ${res.new_alerts} 条提醒` : ''}`);
      closeDrawer();
      const rest = { ...params }; delete rest.id;
      navigate('events', rest);
    } catch (err) { toast(err.message, 'error'); }
  });
}
