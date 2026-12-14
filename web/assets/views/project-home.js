import { api, can, country, dataBadge, empty, fmtDate, html, industry, mount, tierBadge, zh } from '../app.js';
import { decisionList } from './decisions.js';
import { listPreview } from '../lists.js';

const STATUS = { operating: '在营', construction: '在建', prospect: '拟投' };

async function detail(root, id) {
  const [p, results] = await Promise.all([api('/projects/' + encodeURIComponent(id)), api('/v1/decisions?project_id=' + encodeURIComponent(id))]);
  const signals = p.relations.filter((r) => r.tier !== 'rejected' && r.event.review_status !== 'rejected');
  mount(root, html`<div class="page-head"><div><a href="#/project-home" class="small">← 全部项目</a><h1>${p.name}</h1>
    <p>${p.code} · ${country(p.country)} · ${industry(p.industry)} · ${STATUS[p.status]} ${dataBadge(p.data_status)}</p></div>
    <div class="right">${can('analyst') ? html`<a class="btn" href="#/projects?id=${p.id}">编辑台账</a><a class="btn primary" href="#/assess?project_id=${p.id}">发起研判</a>` : ''}</div></div>
    <section class="card flat"><div class="section-head"><h2>研判记录</h2></div>${listPreview(results, decisionList)}</section>
    <div class="assessment-columns">
      <section class="card flat"><div class="section-head"><h2>项目依赖</h2></div>
        ${p.dependencies.length ? html`<ul class="plain">${p.dependencies.map((d) => html`<li>${zh('dependency_kinds', d.kind)} · ${d.name}</li>`)}</ul>`
          : html`<p class="muted">尚未登记依赖，系统只能按有限资料做匹配。</p>`}
        ${p.location ? html`<p class="muted small">位置：${p.location}</p>` : ''}</section>
      <section class="card flat"><div class="section-head"><h2>事件线索</h2><span class="muted">点开查看出处</span></div>
        ${signals.length ? listPreview(signals, (items) => html`<div class="list">${items.map((r) => html`
          <article class="item"><div class="meta">${tierBadge(r.tier)} ${fmtDate(r.event.event_date)}</div><a href="#/events?id=${r.event.id}">${r.event.title}</a></article>`)}</div>`, { size: 5 })
          : html`<p class="muted">暂无采集匹配记录。</p>`}</section>
    </div>`);
}

export async function render(root, params) {
  if (/^\d+$/.test(params.id || '')) return detail(root, params.id);
  const projects = await api('/projects');
  mount(root, html`<div class="page-head"><div><h1>项目总览</h1><p>以项目为中心查看风险线索、依赖和研判记录。</p></div>
    <div class="right"><a class="btn" href="#/projects">项目台账</a></div></div>
    ${projects.length ? html`<div class="cards">${projects.map((p) => html`<article class="card project-tile">
      <div class="badges"><span class="eyebrow">${p.code} · ${country(p.country)} · ${STATUS[p.status]}</span>${dataBadge(p.data_status)}</div>
      <h2><a href="#/project-home?id=${p.id}">${p.name}</a></h2>
      <p class="muted small">${industry(p.industry)} · ${p.dependencies.length} 项依赖 · ${p.relation_counts.pending || 0} 条待核实线索</p>
      <div class="actions"><a class="btn sm" href="#/project-home?id=${p.id}">查看项目</a>
        ${can('analyst') ? html`<a class="btn sm ghost" href="#/assess?project_id=${p.id}">发起研判</a>` : ''}</div>
    </article>`)}</div>` : html`<section class="card first-project">
      <h2>从第一个项目开始</h2>
      <p>登记项目的国家和行业后，Radar 会标出与项目匹配的商机。补充作业地点和供应商后，还能跟踪相关风险。</p>
      <div class="actions">
        ${can('analyst') ? html`<a class="btn primary" href="#/projects?create=1">登记项目</a>` : html`<span class="muted">请联系分析员登记项目。</span>`}
        <a class="btn" href="#/radar">浏览商机</a>
      </div>
      ${can('analyst') ? html`<p class="small muted">从商机开始时，打开「核验详情」，选择「转为拟投项目」即可预填资料。</p>` : ''}
    </section>`}`);
}
