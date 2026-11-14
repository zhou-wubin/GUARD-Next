import { api, can, country, dataBadge, empty, fmtDate, html, industry, mount, segment, sevBadge, tierBadge } from '../app.js';
import { decisionList } from './decisions.js';
import { listPreview } from '../lists.js';

const STATUS = { operating: '在营', construction: '在建', prospect: '拟投' };

function timeline(project, rels) {
  const current = rels.filter((r) => r.event.freshness === 'current' && r.tier !== 'rejected' && r.event.review_status !== 'rejected');
  const history = rels.filter((r) => r.event.freshness === 'history' && r.tier !== 'rejected' && r.event.review_status !== 'rejected');
  const row = (r) => html`
    <div class="tl-row"><div class="when">${fmtDate(r.event.event_date)}</div>
      <div><div class="badges">${tierBadge(r.tier)}${sevBadge(r.event.severity, r.event.kind)}${dataBadge(r.event.data_status)}</div>
        <a href="#/events?id=${r.event.id}">${r.event.title}</a>
        <div class="small muted">${(r.basis || []).map((b) => b.detail).join('；')}</div></div></div>`;
  return html`
    <article class="card">
      <div class="badges"><span class="eyebrow">${country(project.country)} · ${segment(project.industry, project.segment) || industry(project.industry)} · ${STATUS[project.status] || project.status}</span>${dataBadge(project.data_status)}</div>
      <h3 style="margin:4px 0 10px">${project.name} <span class="muted mono">${project.code}</span></h3>
      <div class="timeline">
        ${current.length ? listPreview(current, (items) => items.map(row), { label: '查看更多当前事件' })
          : html`<p class="small muted">当前没有关联事件。</p>`}
        ${history.length ? html`<details class="list-more"><summary>查看历史背景 · ${history.length} 条</summary>${history.map(row)}</details>` : ''}
      </div>
      <div class="actions" style="margin-top:12px"><a class="btn sm" href="#/project-home?id=${project.id}">项目详情</a>
      ${can('analyst') ? html`<a class="btn sm" href="#/projects?id=${project.id}">编辑依赖</a>
        <a class="btn sm" href="#/assess?project_id=${project.id}">发起研判</a>` : ''}</div>
    </article>`;
}

function column(title, desc, variant, rels) {
  return html`<div>
    <div class="col-head ${variant}"><h3>${title}</h3><p>${desc}</p></div>
    ${rels.length ? listPreview(rels, (items) => html`<div class="list">${items.map((r) => html`
      <div class="item">
        <div class="meta">${tierBadge(r.tier)}<span>${r.project.code} ${r.project.name}</span></div>
        <a href="#/events?id=${r.event.id}">${r.event.title}</a>
        <div class="small muted">${(r.basis || []).map((b) => b.detail).join('；')}</div>
        ${r.tier === 'pending' && can('analyst') ? html`<div><a class="btn sm" href="#/assess?project_id=${r.project.id}&event_id=${r.event.id}">去核验</a></div>` : ''}
      </div>`)}</div>`) : html`<p class="small muted" style="padding:6px 4px">暂无</p>`}</div>`;
}

export async function render(root) {
  const [stats, projects, rels, decisions] = await Promise.all([
    api('/stats'), api('/projects'), api('/relations'), api('/v1/decisions?publication=published&limit=20'),
  ]);
  if (!projects.length) {
    mount(root, html`<div class="card">${empty('还没有登记项目', '项目风险监控以项目台账为基础：登记项目所在地点、运输路线、服务商和合同对手方后，系统才能判断事件是否影响项目。', { href: '#/projects', label: '去登记项目' })}</div>`);
    return;
  }
  const byProject = Object.groupBy ? Object.groupBy(rels, (r) => r.project.id) : rels.reduce((m, r) => ((m[r.project.id] ||= []).push(r), m), {});
  const current = rels.filter((r) => r.event.freshness === 'current' && r.event.review_status !== 'rejected');
  const confirmed = decisions.filter((d) => d.status === 'published' && d.review?.outcome === 'confirmed');
  mount(root, html`
    <div class="page-head"><div><h1>项目风险监控</h1><p>${projects.length} 个在管项目的风险动态、关系证据与下一步动作</p></div>
      <div class="right"><a class="btn" href="#/brief">打开早间简报</a>${can('analyst') ? html`<a class="btn primary" href="#/queue">进入关系核验</a>` : ''}</div></div>

    <div class="kpis">
      <div class="kpi brand"><span>在管项目</span><b>${stats.projects}</b><small>${stats.countries.map(country).join(' · ')}</small></div>
      <div class="kpi red"><span>已发布直接影响</span><b>${confirmed.length}</b><small>最近 20 条发布中的当前影响</small></div>
      <div class="kpi amber"><span>待核实</span><b>${stats.pending}</b><small>依赖名称在报道中出现</small></div>
      <div class="kpi blue"><span>间接关联</span><b>${stats.indirect}</b><small>仅进入关注</small></div>
    </div>

    <div class="rule-note"><b>时间性规则：</b>超出设定时效且没有新事态的事件归入历史背景。</div>

    ${confirmed.length ? html`<section class="card flat"><div class="section-head"><h2>已发布直接影响</h2></div>${listPreview(confirmed, decisionList)}</section>` : ''}

    <section>
      <div class="section-head"><h2>项目风险动态时间线</h2><span class="muted">当前告警与历史背景分区</span></div>
      ${listPreview(projects, (items) => html`<div class="cards">${items.map((p) => timeline(p, byProject[p.id] || []))}</div>`, { label: '查看更多项目' })}
    </section>

    <section>
      <div class="section-head"><h2>事件—项目关系证据</h2><span class="muted">原有匹配与核验记录</span></div>
      <div class="grid-3">
        ${column('已核实直接影响', '需同时具备地点 / 路线 / 服务商 / 合同之一，以及业务确实受扰的证据', 'red', current.filter((r) => r.tier === 'direct_verified'))}
        ${column('间接关联', '依赖名称命中（待核实）或机制、行业相似，不足以证明影响 · 仅进入关注', 'blue', current.filter((r) => r.tier === 'pending' || r.tier === 'indirect'))}
        ${column('尚无直接项目关系', '事件真实不等于已证明影响项目 · 不触发提醒', 'muted', current.filter((r) => r.tier === 'weak'))}
      </div>
    </section>`);
}

