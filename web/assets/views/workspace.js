import { api, can, country, dataBadge, fmtDate, html, mount } from '../app.js';
import { decisionList } from './decisions.js';

const DATE = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' });

function metric(label, value, href, tone = '') {
  return html`<a class="work-metric ${tone}" href="${href}">
    <span>${label}</span><strong>${value}</strong><span class="work-metric-arrow" aria-hidden="true">→</span>
  </a>`;
}

function impactCard(d) {
  return html`<article class="work-impact">
    <div class="work-impact-meta"><span>${d.project.code} · ${d.project.name}</span>${d.sample ? dataBadge('prototype_demo') : ''}</div>
    <h3><a href="#/decisions?id=${d.decision_id}">${d.event.title}</a></h3>
    <p>${d.review.disruption?.detail || d.review.note}</p>
    <a class="work-impact-link" href="#/decisions?id=${d.decision_id}">查看结论与证据 <span aria-hidden="true">→</span></a>
  </article>`;
}

function queueItem({ item, href, status, action, detail }) {
  return html`<article class="work-task">
    <div class="work-task-copy">
      <div class="work-task-meta"><span>${status}</span><span>${item.project.code} · ${item.project.name}</span></div>
      <h3>${item.event.title}</h3>
      ${detail ? html`<p>${detail}</p>` : ''}
    </div>
    <a class="btn sm" href="${href}" aria-label="${action}：${item.event.title}">${action} <span aria-hidden="true">→</span></a>
  </article>`;
}

function queuePanel(items) {
  return html`<section class="work-queue" aria-labelledby="work-queue-title">
    <div class="work-panel-head"><h2 id="work-queue-title">待办事项</h2><a href="#/queue">查看队列 <span aria-hidden="true">→</span></a></div>
    ${items.length
      ? html`<div class="work-feed">${items.slice(0, 4).map(queueItem)}</div>`
      : html`<div class="card flat work-empty"><p>暂无待办</p><a href="#/events">查看事件库 <span aria-hidden="true">→</span></a></div>`}
  </section>`;
}

export async function render(root) {
  const staff = can('analyst');
  const [stats, records, published, drafts, candidates, opportunities] = await Promise.all([
    api('/stats'), api('/v1/decisions?limit=6'), api('/v1/decisions?publication=published&limit=20'),
    staff ? api('/v1/decisions?publication=draft&limit=100') : [], staff ? api('/v1/assessment-candidates') : [],
    api('/radar?days=90&view=deadlines').catch(() => null),
  ]);
  const direct = published.filter((d) => d.status === 'published' && d.review?.outcome === 'confirmed');
  const recent = records.filter((d) => !direct.some((entry) => entry.decision_id === d.decision_id)).slice(0, 4);
  const needsReview = drafts.filter((d) => !d.review || d.status === 'needs_review');
  const ready = drafts.filter((d) => d.review && d.status !== 'needs_review');
  const pendingTasks = needsReview.map((d) => ({
    item: d, href: '#/decisions?id=' + d.decision_id,
    status: d.status === 'needs_review' ? '需重新评估' : '待补证',
    action: d.status === 'needs_review' ? '查看复核' : '去核验', detail: d.match.questions[0],
  }));
  const readyTasks = ready.map((d) => ({
    item: d, href: '#/decisions?id=' + d.decision_id, status: '待发布', action: '去发布',
  }));
  const candidateTasks = candidates.map((r) => ({
    item: r, href: '#/assess?project_id=' + r.project.id + '&event_id=' + r.event.id,
    status: '待发起研判', action: '发起研判',
  }));
  const taskGroups = [pendingTasks, readyTasks, candidateTasks];
  const visibleTasks = [...taskGroups.flatMap((group) => group.slice(0, 1)),
    ...taskGroups.flatMap((group) => group.slice(1))];
  const lastRun = stats.last_run;
  const now = new Date();

  mount(root, html`
    <header class="work-heading">
      <div>
        <time class="work-date" datetime="${now.toISOString()}">${DATE.format(now)}</time>
        <h1>我的业务工作台</h1>
        <p>${lastRun?.finished_at ? '最近采集 ' + fmtDate(lastRun.finished_at, true) : lastRun ? '采集尚未结束' : '暂无采集记录'}</p>
      </div>
      <div class="work-heading-actions">
        <a class="btn" href="#/radar">发现商机</a><a class="btn" href="#/brief">早间简报</a>
        ${staff ? html`<a class="btn primary" href="#/assess">发起研判 <span aria-hidden="true">→</span></a>` : ''}
      </div>
    </header>
    <section class="work-metrics" aria-label="项目与研判概况">
      ${staff
        ? metric('待核验', needsReview.length + candidates.length, '#/queue', 'metric-amber')
        : metric('当前风险线索', stats.pending, '#/brief', 'metric-amber')}
      ${staff ? metric('待发布', ready.length, '#/queue', 'metric-blue') : ''}
      ${metric('近期确认影响', direct.length, '#/decisions', 'metric-red')}
      ${metric('在管项目', stats.projects, '#/project-home', 'metric-brand')}
    </section>
    <div class="work-columns ${staff ? 'work-with-queue' : ''}">
      ${staff ? queuePanel(visibleTasks) : ''}
      <section class="work-results" aria-labelledby="work-results-title">
        <div class="work-panel-head"><h2 id="work-results-title">已确认直接影响</h2><a href="#/decisions">全部研判 <span aria-hidden="true">→</span></a></div>
        ${direct.length ? html`<div class="work-feed">${direct.slice(0, 3).map(impactCard)}</div>`
          : html`<div class="card flat work-empty"><p>暂无已发布的当前直接影响</p></div>`}
      </section>
    </div>
    <section class="card flat work-recent"><div class="work-panel-head"><h2>采购截止日历</h2><a href="#/radar-deadlines">查看完整日历 →</a></div>
      ${opportunities === null ? html`<p class="muted">暂时无法读取采购日历，请稍后重试。</p>` : opportunities.items.length ? html`<div class="work-feed">${opportunities.items.slice(0,5).map(e => html`<article class="work-task"><div class="work-task-copy"><div class="small muted">${country(e.country)} · ${e.detail.deadline} · 剩 ${e.detail.days_left} 天 ${dataBadge(e.data_status)}</div><h3><a href="#/events?id=${e.id}">${e.title}</a></h3></div><a class="btn sm" href="#/events?id=${e.id}">核验</a></article>`)}</div>` : html`<p class="muted">当前90天公告范围内暂无有效截止日期。</p>`}
      <p class="small muted">当前为共享商机库日历，并非个人订阅。以原公告为准。</p></section>
    ${recent.length ? html`<section class="card flat work-recent"><div class="work-panel-head"><h2>近期其他研判</h2></div>
      ${decisionList(recent, { showEmpty: false })}</section>` : ''}`);
}
