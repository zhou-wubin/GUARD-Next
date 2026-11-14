import { alertBadge, alertVariant, api, can, empty, fmtDate, html, mount, navigate, refreshCounts } from '../app.js';
import { pageLinks, pageNumber } from '../lists.js';

const TABS = [['', '全部'], ['strong', '强提醒'], ['watch', '关注'], ['weak', '弱提醒'], ['opportunity', '机会'], ['unread', '未读']];
const PAGE_SIZE = 10;

export async function render(root, params) {
  const tab = params.tab || '';
  const qs = tab === 'unread' ? '?unread=true' : tab ? `?kind=${tab}` : '';
  const alerts = await api('/alerts' + qs);
  const page = Math.min(pageNumber(params.page), Math.max(1, Math.ceil(alerts.length / PAGE_SIZE)));
  const visible = alerts.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  mount(root, html`
    <div class="page-head"><div><h1>消息中心</h1><p>关注对象与在管项目触发的推送历史；只有已核实直接影响会成为强提醒</p></div>
      <div class="right"><button class="btn" id="readAll" type="button">全部标为已读</button></div></div>
    <div class="tabs" role="tablist">${TABS.map(([k, label]) => html`<button type="button" role="tab" data-tab="${k}" class="${k === tab ? 'active' : ''}" aria-selected="${k === tab}">${label}</button>`)}</div>
    ${visible.length ? html`<div class="list">${visible.map((a) => html`
      <article class="item ${alertVariant(a.kind)}" data-id="${a.id}" style="${a.read ? 'opacity:.72' : ''}">
        <div class="meta">${alertBadge(a.kind)}${a.read ? '' : html`<span class="badge amber">未读</span>`}${a.pushed ? html`<span class="badge brand">已推送</span>` : ''}
          <span class="mono">${fmtDate(a.created_at, true)}</span></div>
        <h3>${a.title}</h3>
        <ol class="plain small" style="list-style:none;padding:0">
          <li>① ${a.body.hit}</li><li>② ${a.body.tier}</li><li>③ ${a.body.action}</li></ol>
        <div class="actions">
          ${a.event_id ? html`<a class="btn sm" href="#/events?id=${a.event_id}">查看事件</a>` : ''}
          ${can('analyst') && a.project_id && a.event_id && a.kind === 'watch' ? html`<a class="btn sm" href="#/assess?project_id=${a.project_id}&event_id=${a.event_id}">去核验</a>` : ''}
          ${a.read ? '' : html`<button class="btn sm ghost" type="button" data-read="${a.id}">标为已读</button>`}
        </div>
      </article>`)}</div>`
    : html`<div class="card">${empty('暂无消息', '在管项目命中新事件、或关注对象出现新事态时，这里会出现提醒。')}</div>`}
    ${pageLinks('messages', params, page, PAGE_SIZE, alerts.length)}`);

  root.querySelectorAll('[data-tab]').forEach((b) => b.addEventListener('click', () => navigate('messages', b.dataset.tab ? { tab: b.dataset.tab } : {})));
  root.querySelector('#readAll').addEventListener('click', async () => { await api('/alerts/read-all', { method: 'POST' }); refreshCounts(); render(root, params); });
  root.querySelectorAll('[data-read]').forEach((b) => b.addEventListener('click', async () => {
    await api(`/alerts/${b.dataset.read}/read`, { method: 'POST' });
    refreshCounts();
    render(root, params);
  }));
}
