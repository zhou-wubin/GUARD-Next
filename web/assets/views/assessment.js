import { api, can, empty, fmtDate, html, mount, navigate, options } from '../app.js';

export async function render(root, params) {
  if (!can('analyst')) {
    mount(root, html`<div class="card">${empty('当前账号没有发起权限', '可前往研判记录查看已发布结论。', { href: '#/decisions', label: '研判记录' })}</div>`);
    return;
  }
  const [projects, recent, selected] = await Promise.all([
    api('/projects'), api('/events?kind=risk&limit=200'),
    /^\d+$/.test(params.event_id || '') ? api('/events/' + params.event_id).catch((err) => { if (err.status !== 404) throw err; return null; }) : null,
  ]);
  const events = recent.items.filter((e) => e.review_status !== 'rejected');
  if (selected?.kind === 'risk' && selected.review_status !== 'rejected' && !events.some((e) => e.id === selected.id)) events.unshift(selected);
  mount(root, html`<div class="page-head"><div><h1>发起项目研判</h1><p>选择一个项目和一条风险事件，查看可能的影响和待补证据。</p></div></div>
    <form class="card form" id="assessmentForm">
      <div class="assessment-columns">
        <label class="field"><span>项目</span><select name="project_id" required>${options(Object.fromEntries(projects.map((p) => [p.id, p.code + ' · ' + p.name])), params.project_id || '', { blank: '选择项目' })}</select></label>
        <label class="field"><span>风险事件</span><select name="event_id" required>${options(Object.fromEntries(events.map((e) => [e.id, fmtDate(e.event_date) + ' · ' + e.title])), params.event_id || '', { blank: '选择事件' })}</select></label>
      </div>
      <p class="muted small">首次评估会生成草稿；已发布的项目和事件组合会打开现有结论。</p>
      <p id="assessError" class="form-error" hidden role="alert"></p>
      <div><button class="btn primary" type="submit">开始评估</button>
        <a class="btn ghost" href="#/events">去事件库查找</a></div>
    </form>`);
  const form = root.querySelector('#assessmentForm');
  form.querySelector('button').disabled = !projects.length || !events.length;
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = new FormData(form);
    const button = e.submitter;
    const error = form.querySelector('#assessError');
    button.disabled = true;
    error.hidden = true;
    try {
      const d = await api('/v1/assessments', { method: 'POST', body: { project_id: Number(f.get('project_id')), event_id: Number(f.get('event_id')) } });
      navigate('decisions', { id: d.decision_id });
    } catch (err) { error.textContent = err.message; error.hidden = false; }
    finally { button.disabled = false; }
  });
}
