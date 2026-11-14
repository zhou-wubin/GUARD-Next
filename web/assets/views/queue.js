import { api, can, empty, html, mount } from '../app.js';
import { decisionList } from './decisions.js';

export async function render(root) {
  if (!can('analyst')) {
    mount(root, html`<div class="card">${empty('当前账号没有核验权限', '可以查看已发布研判。', { href: '#/decisions', label: '研判记录' })}</div>`);
    return;
  }
  const [drafts, signals] = await Promise.all([
    api('/v1/decisions?publication=draft&limit=100'), api('/v1/assessment-candidates'),
  ]);
  const todo = drafts.filter((d) => !d.review || d.status === 'needs_review');
  const ready = drafts.filter((d) => d.review && d.status !== 'needs_review');
  mount(root, html`<div class="page-head"><div><h1>关系核验工作台</h1><p>先补项目关系与业务受扰证据，再确认结论。</p></div>
    <div class="right"><a class="btn" href="#/decisions">研判记录</a><a class="btn primary" href="#/assess">发起研判</a></div></div>
    <section class="card flat"><div class="section-head"><h2>待补证或需复核 · ${todo.length}</h2></div>${decisionList(todo)}</section>
    <section class="card flat"><div class="section-head"><h2>核验完成，待发布 · ${ready.length}</h2></div>${decisionList(ready)}</section>
    <section class="card flat"><div class="section-head"><h2>待处理的采集线索</h2></div>
      ${signals.length ? html`<div class="list">${signals.map((r) => html`<article class="item">
        <span class="muted small">${r.project.code} · ${r.project.name}</span><h3>${r.event.title}</h3>
        <div><a class="btn sm" href="#/assess?project_id=${r.project.id}&event_id=${r.event.id}">发起研判</a></div>
      </article>`)}</div>` : html`<p class="muted">暂无待处理的采集线索。</p>`}</section>`);
}
