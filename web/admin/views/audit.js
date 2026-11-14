import { api, empty, fmtDate, html, mount, navigate, raw, toast } from '../admin.js';

const PAGE = 50;
const GROUPS = { '': '全部操作', settings: '配置', taxonomy: '词典', source: '信源', pipeline: '采集', relabel: '重新打标',
  user: '账号', event: '事件', suggestion: '纠错建议', relation: '关系核验', project: '项目' };

function detail(r) {
  const show = (v) => (v === null || v === undefined ? '（无）' : JSON.stringify(v, null, 2));
  return html`<div class="grid-2 small" style="margin-top:8px">
    <div><b>改动前</b><pre class="audit-json">${show(r.before)}</pre></div>
    <div><b>改动后</b><pre class="audit-json">${show(r.after)}</pre></div></div>`;
}

export async function render(root, params) {
  const offset = Number(params.offset || 0);
  const qs = new URLSearchParams({ limit: PAGE, offset });
  if (params.action) qs.set('action', params.action);
  if (params.user) qs.set('username', params.user);
  const data = await api(`/admin/audit?${qs}`);
  mount(root, html`
    <div class="page-head"><div><h1>操作日志</h1><p>谁、什么时候、改了什么。配置和词典的改动可以回滚；只能回滚某个对象最近的一次改动。</p></div></div>
    <div class="filters">
      <select id="actionSel" aria-label="操作类型">${Object.entries(GROUPS).map(([k, v]) => html`<option value="${k}" ${k === (params.action || '') ? raw('selected') : ''}>${v}</option>`)}</select>
      <select id="userSel" aria-label="操作人"><option value="">全部操作人</option>${data.users.map((u) => html`<option value="${u}" ${u === params.user ? raw('selected') : ''}>${u}</option>`)}</select>
      <span class="muted small">共 ${data.total} 条</span></div>
    ${data.items.length ? html`<div class="card flat" style="padding:0"><div class="table-wrap"><table>
      <thead><tr><th>时间</th><th>操作人</th><th>操作</th><th>内容</th><th></th></tr></thead>
      <tbody>${data.items.map((r) => html`<tr data-id="${r.id}">
        <td class="mono small" style="white-space:nowrap">${fmtDate(r.at, true)}<div class="muted">#${r.id}</div></td>
        <td>${r.username}</td><td style="white-space:nowrap">${r.action_zh}</td>
        <td class="small">${r.summary}${r.reverted_at ? html`<div class="muted">已由 ${r.reverted_by} 于 ${fmtDate(r.reverted_at, true)} 回滚</div>` : ''}
          ${r.before || r.after ? html`<details><summary class="muted">改动详情</summary>${detail(r)}</details>` : ''}</td>
        <td style="white-space:nowrap">${r.revertible ? html`<button class="btn sm" type="button" data-revert="${r.id}">回滚</button>` : ''}</td></tr>`)}</tbody>
      </table></div></div>
      <div style="display:flex;gap:8px;justify-content:flex-end">
        ${offset > 0 ? html`<button class="btn sm" type="button" data-page="${Math.max(0, offset - PAGE)}">上一页</button>` : ''}
        ${offset + PAGE < data.total ? html`<button class="btn sm" type="button" data-page="${offset + PAGE}">下一页</button>` : ''}</div>`
    : html`<div class="card flat">${empty('没有记录', '换个筛选条件试试。')}</div>`}`);

  const go = (extra) => {
    const next = { action: root.querySelector('#actionSel').value, user: root.querySelector('#userSel').value, ...extra };
    navigate('audit', Object.fromEntries(Object.entries(next).filter(([, v]) => v)));
  };
  root.querySelector('#actionSel').addEventListener('change', () => go({}));
  root.querySelector('#userSel').addEventListener('change', () => go({}));
  root.querySelectorAll('[data-page]').forEach((b) => b.addEventListener('click', () => go({ offset: b.dataset.page })));
  root.querySelectorAll('[data-revert]').forEach((b) => b.addEventListener('click', async () => {
    if (!confirm(`回滚 #${b.dataset.revert}？会把对应的配置或词典恢复到这次修改之前的样子。`)) return;
    try {
      const res = await api(`/admin/audit/${b.dataset.revert}/revert`, { method: 'POST' });
      toast(res.message);
      render(root, params);
    } catch (err) { toast(err.message, 'error'); }
  }));
}
