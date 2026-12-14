import { api, fmtDate, html, mount, toast } from '../admin.js';

const STATUS = { ok: '成功', partial: '部分失败', error: '失败', running: '运行中' };
let pollTimer = null;

function jobLine(job) {
  if (job.running) return html`<p><span class="status-dot running"></span>「${job.running}」运行中，开始于 ${fmtDate(job.started_at, true)}。完成后本页自动刷新。</p>`;
  if (!job.last) return html`<p class="muted">没有正在运行的任务。</p>`;
  const r = job.last.result;
  const summary = job.last.name === '重新打标' && r
    ? `：文章 ${r.articles} 篇，大模型调用 ${r.llm_calls ?? 0} 次，新事件 ${r.events}，新提醒 ${r.alerts}`
    : '';
  return html`<p class="muted">上一个任务「${job.last.name}」${job.last.ok ? `已完成${summary}` : `失败：${job.last.error}`} · ${fmtDate(job.last.finished_at, true)}</p>`;
}

function watch(root, wasRunning) {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(async () => {
    if (root.dataset.route !== 'tasks') return; // 已切到别的页面
    const job = await api('/admin/jobs');
    if (job.running) { watch(root, true); return; }
    if (wasRunning) {
      toast(job.last?.ok ? `「${job.last.name}」已完成` : `「${job.last?.name}」失败：${job.last?.error}`, job.last?.ok ? '' : 'error');
      render(root);
    }
  }, 3000);
}

export async function render(root) {
  const data = await api('/admin/pipeline/runs?limit=20');
  const job = data.job;
  const issues = new Map();
  for (const run of data.items) {
    for (const error of run.errors) {
      const source = error.source || '未标明信源';
      const message = String(error.error || '');
      const reason = /\b404\b/.test(message) ? '地址未找到（404），请核对订阅地址'
        : /\b429\b/.test(message) ? '请求受限（429），请检查抓取频率'
        : /timeout|timed out|超时/i.test(message) ? '连接超时，检查下次定时采集结果'
        : '请查看对应采集记录';
      const key = JSON.stringify([source, reason]);
      const item = issues.get(key) || {source, reason, count:0, last:run.started_at};
      item.count++;
      issues.set(key, item);
    }
  }
  mount(root, html`
    <div class="page-head"><div><h1>采集与任务</h1><p>手动采集、查看每次采集的结果和错误、按当前规则重新打标。同一时间只运行一个任务。</p></div>
      <div class="right"><button class="btn primary" type="button" id="runBtn" ${job.running ? 'disabled' : ''}>立即采集</button></div></div>

    ${issues.size ? html`<section class="card run-issues">
      <div class="section-head"><h2>最近 ${data.items.length} 次采集中的异常</h2><a href="#/sources">管理信源 →</a></div>
      <p class="small muted">按信源和原因汇总，历史错误可能已经恢复。</p>
      ${[...issues.values()].sort((a,b)=>b.count-a.count).map(item=>html`<div class="run-issue">
        <strong>${item.source}</strong><span>${item.reason}</span><small>${item.count} 次 · 最近 ${fmtDate(item.last,true)}</small>
      </div>`)}
    </section>` : ''}
    <section class="card"><div class="section-head"><h2>当前任务</h2></div>${jobLine(job)}</section>

    <section class="card">
      <div class="section-head"><h2>重新打标</h2><span class="muted">改了词典、提示词或模型后，用当前规则重标已入库文章并重建事件</span></div>
      <form class="form" id="relabelForm">
        <div class="check-grid">
          <label><input type="checkbox" name="use_llm" checked />使用大模型（只给规则打标的文章补调用，已有大模型标签默认复用）</label>
          <label><input type="checkbox" name="force_llm" />已有大模型标签的文章也重新调用（改了提示词时用）</label>
        </div>
        <div class="info-note">样例数据、人工锁定标签或做过核验的事件不会被改动。执行前先预览要处理多少篇、预计花多少钱。</div>
        <div id="relabelPlan"></div>
        <div style="display:flex;gap:8px"><button class="btn" type="submit">预览</button>
          <button class="btn primary" type="button" id="relabelRun" hidden>确认执行</button></div>
      </form>
    </section>

    <section>
      <div class="section-head"><h2>采集记录</h2></div>
      ${data.items.length ? html`<div class="card flat" style="padding:0"><div class="table-wrap"><table>
        <thead><tr><th>开始</th><th>触发</th><th>状态</th><th>抓取</th><th>新文章</th><th>相关</th><th>新事件</th><th>更新事件</th><th>新关系</th><th>新告警</th><th>大模型</th></tr></thead>
        <tbody>${data.items.map((r) => html`<tr>
          <td class="mono small">${fmtDate(r.started_at, true)}</td><td>${r.trigger === 'schedule' ? '定时' : '手动'}</td>
          <td><span class="status-dot ${r.status === 'ok' ? 'ok' : r.status === 'running' ? 'running' : 'error'}"></span>${STATUS[r.status]}
            ${r.errors.length ? html`<details class="small"><summary>${r.errors.length} 个错误</summary><ul class="plain">${r.errors.map((e) => html`<li>${e.source}：${e.error}</li>`)}</ul></details>` : ''}</td>
          <td class="num">${r.fetched}</td><td class="num">${r.new_articles}</td><td class="num">${r.relevant}</td><td class="num">${r.new_events}</td>
          <td class="num">${r.updated_events}</td><td class="num">${r.new_relations}</td><td class="num">${r.new_alerts}</td><td class="num">${r.llm_calls}</td></tr>`)}</tbody></table></div></div>`
      : html`<div class="card flat"><p class="muted">还没有采集记录，点右上角「立即采集」跑第一次。</p></div>`}
    </section>`);

  if (job.running) watch(root, true);

  root.querySelector('#runBtn').addEventListener('click', async () => {
    const res = await api('/admin/pipeline/run', { method: 'POST' });
    if (!res.started) { toast(res.message, 'error'); return; }
    toast('采集已开始');
    render(root);
  });

  const form = root.querySelector('#relabelForm');
  const runBtn = root.querySelector('#relabelRun');
  const options = () => ({ use_llm: form.use_llm.checked, force_llm: form.force_llm.checked });
  form.addEventListener('change', () => { runBtn.hidden = true; root.querySelector('#relabelPlan').innerHTML = ''; });
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const p = await api('/admin/relabel/preview', { method: 'POST', body: options() });
      root.querySelector('#relabelPlan').innerHTML = html`<div class="info-note">将处理 <b>${p.articles}</b> 篇文章：调用大模型 <b>${p.llm_calls_planned}</b> 次（复用已有大模型标签 ${p.llm_reused} 篇），
        重建 ${p.events_rebuilt} 个事件，保留 ${p.events_protected} 个人工核验 / 样例事件。预计费用约 <b>$${p.estimated_cost_usd}</b>。</div>`.s;
      runBtn.hidden = false;
    } catch (err) { toast(err.message, 'error'); }
  });
  runBtn.addEventListener('click', async () => {
    const res = await api('/admin/relabel', { method: 'POST', body: options() });
    if (!res.started) { toast(res.message, 'error'); return; }
    toast('重新打标已开始，完成后本页自动刷新');
    render(root);
  });
}
