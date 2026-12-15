import { api, fmtDate, html, mount } from '../admin.js';

const STATUS = { ok: '成功', partial: '部分失败', error: '失败', running: '运行中' };

function productionChart(rows) {
  if(!rows.length)return html`<div class="card flat"><p class="muted">暂无采集产出记录。</p></div>`;
  const runs=rows.slice(0,14).reverse(),max=Math.max(1,...runs.flatMap(row=>[row.new_articles,row.relevant]));
  return html`<section class="card console-output"><div class="section-head"><h2>采集产出</h2><span class="muted">最近 ${runs.length} 次任务</span><div class="console-chart-legend"><span>入库文章</span><span>相关内容</span></div></div>
    <div class="console-bars" role="img" aria-label="最近采集任务的入库文章及相关内容数量">${runs.map(row=>html`<div class="console-bar-column"><div class="console-bar-pair"><span style="height:${Math.max(0,row.new_articles/max*100)}%" title="入库文章 ${row.new_articles}"></span><span style="height:${Math.max(0,row.relevant/max*100)}%" title="相关内容 ${row.relevant}"></span></div><small>${fmtDate(row.started_at).slice(5)}</small></div>`)}</div><p class="small muted">统计单位为每次采集任务；具体数值可在下方记录表核对。</p></section>`;
}

export async function render(root) {
  const o = await api('/admin/overview');
  const failed = o.last_runs.filter(r => ['partial','error'].includes(r.status));
  const counts = o.service_counts || {};
  const llm = o.llm;
  mount(root, html`
    <div class="page-head"><div><h1>运营概览</h1><p>采集、打标、推送的运行状态。数字按服务器所在时区的今天统计。</p></div>
      <div class="right"><a class="btn" href="#/catalog">数据目录与审核</a><a class="btn primary" href="#/tasks">去采集与任务</a></div></div>

    <section class="card service-inbox">
      <div class="section-head"><h2>客户服务</h2><a href="#/client-services">全部需求 →</a></div>
      <div class="service-steps">${[['submitted','待受理'],['clarifying','沟通中'],['quoted','待客户确认'],['confirmed','待启动'],['in_progress','进行中'],['delivered','已交付']].map(([key,label])=>html`
        <a href="#/client-services?status=${key}"><span>${label}</span><strong>${counts[key]||0}</strong></a>`)}</div>
    </section>
    ${o.worker.stale ? html`<div class="rule-note"><b>定时采集没有在跑：</b>${o.worker.last_scheduled_run
      ? `最近一次定时采集在 ${fmtDate(o.worker.last_scheduled_run, true)}，已超过 2 小时。`
      : '还没有任何定时采集记录。'}请确认服务器上的 worker 进程（qianshao worker）在运行。</div>` : ''}
    ${o.sources.error ? html`<div class="rule-note"><b>${o.sources.error} 个信源最近一次采集失败，</b><a href="#/sources">去信源管理查看原因</a>。</div>` : ''}

    <div class="kpis">
      <div class="kpi brand"><span>启用信源</span><b>${o.sources.enabled}</b><small>共 ${o.sources.total} 个 · 异常 ${o.sources.error} 个</small></div>
      <div class="kpi"><span>今日新文章</span><b>${o.today.articles}</b><small>其中判为相关 ${o.today.relevant} 篇</small></div>
      <div class="kpi blue"><span>今日新事件</span><b>${o.today.events}</b><small>新提醒 ${o.today.alerts} 条</small></div>
      <div class="kpi amber"><span>今日大模型调用</span><b>${llm.calls}</b><small>${llm.enabled ? `${({ qwen: '阿里云百炼 · 千问', deepseek: 'DeepSeek', claude: 'Claude' })[llm.provider] || llm.provider} · ${llm.provider === 'qwen' ? '费用见百炼账单' : `约 $${llm.cost_usd}`}${llm.daily_limit ? ` · 上限 ${llm.daily_limit}` : ''}` : '未开启，只用规则打标'}</small></div>
    </div>

    <section class="guard-console-flow" aria-label="数据处理与复核">
      <a class="card" href="#/sources"><b>01 信源采集</b><p>${o.sources.enabled} 个启用 · ${o.sources.error} 个异常</p></a>
      <a class="card" href="#/quality"><b>02 质量复核</b><p>查看待核数据与规则命中</p></a>
      <a class="card" href="#/content"><b>03 内容发布</b><p>核对来源、范围与发布状态</p></a>
      <a class="card" href="#/audit"><b>04 操作审计</b><p>回顾操作记录与变更</p></a>
    </section>
    <div class="grid-2">
      <section class="card"><div class="section-head"><h2>当前任务</h2></div>
        ${o.job.running ? html`<p><span class="status-dot running"></span>「${o.job.running}」运行中，开始于 ${fmtDate(o.job.started_at, true)}</p>`
          : html`<p class="muted">没有正在运行的任务。</p>`}
        ${o.job.last ? html`<p class="small muted" style="margin-top:6px">上一个：「${o.job.last.name}」${o.job.last.ok ? '完成' : `失败：${o.job.last.error}`} · ${fmtDate(o.job.last.finished_at, true)}</p>` : ''}
      </section>
      <section class="card"><div class="section-head"><h2>推送渠道</h2></div>
        ${o.push.configured ? html`<p>已配置 Webhook，推送级别：${o.push.kinds.map((k) => ({ strong: '强提醒', watch: '关注', opportunity: '机会匹配', weak: '弱提醒' })[k]).join('、')}</p>`
          : html`<p class="muted">还没有配置 Webhook，提醒只进消息中心。<a href="#/push">去配置</a></p>`}
      </section>
    </div>

    ${failed.length ? html`<div class="rule-note" role="status">最近 ${o.last_runs.length} 次采集中有 ${failed.length} 次失败或部分失败。
      <a href="#/tasks">查看任务记录</a> · <a href="#/sources">排查信源</a></div>` : ''}
    ${productionChart(o.last_runs)}
    <section>
      <div class="section-head"><h2>最近采集</h2><span class="muted">完整记录在「采集与任务」</span></div>
      ${o.last_runs.length ? html`<div class="card flat" style="padding:0"><div class="table-wrap"><table>
        <thead><tr><th>开始</th><th>触发</th><th>状态</th><th>新文章</th><th>相关</th><th>新事件</th><th>新告警</th><th>大模型</th></tr></thead>
        <tbody>${o.last_runs.map((r) => html`<tr>
          <td class="mono small">${fmtDate(r.started_at, true)}</td><td>${r.trigger === 'schedule' ? '定时' : '手动'}</td>
          <td><span class="status-dot ${r.status === 'ok' ? 'ok' : r.status === 'running' ? 'running' : 'error'}"></span>${STATUS[r.status]}</td>
          <td class="num">${r.new_articles}</td><td class="num">${r.relevant}</td><td class="num">${r.new_events}</td>
          <td class="num">${r.new_alerts}</td><td class="num">${r.llm_calls}</td></tr>`)}</tbody></table></div></div>`
        : html`<div class="card flat"><p class="muted">还没有采集记录。</p></div>`}
    </section>`);
}
