// 费用与用量看板。柱状图在公共模块 /assets/viz.js，每张图都配数据表。
import { api, html, mount, navigate } from '../admin.js';
import { columnChart, legend, redrawOnResize } from '/assets/viz.js';

const RANGES = [[7, '近 7 天'], [30, '近 30 天'], [90, '近 90 天']];
const money = (v) => `$${v < 0.01 && v > 0 ? v.toFixed(4) : v.toFixed(2)}`;

export async function render(root, params) {
  const days = RANGES.some(([d]) => String(d) === params.days) ? Number(params.days) : 30;
  const data = await api(`/admin/usage/dashboard?days=${days}`);
  const t = data.totals;
  const lim = data.limit;
  const pct = lim.daily_limit ? Math.min(100, Math.round((lim.today_calls / lim.daily_limit) * 100)) : 0;
  const articleSeries = [{ key: 'relevant', label: '判为相关', cls: 's-accent' }, { key: 'other', label: '其余文章', cls: 's-muted' }];
  const series = data.days.map((d) => ({ ...d, other: Math.max(0, d.articles - d.relevant) }));

  mount(root, html`
    <div class="page-head"><div><h1>费用与用量</h1><p>大模型调用费用和采集量。${data.note}</p></div></div>
    <div class="filters">${RANGES.map(([d, label]) => html`<button type="button" class="btn sm ${d === days ? 'primary' : ''}" data-days="${d}">${label}</button>`)}</div>

    <div class="kpis">
      <div class="kpi brand"><span>今日费用</span><b>${money(t.today_cost)}</b><small>${t.today_calls} 次调用</small></div>
      <div class="kpi"><span>近 7 天费用</span><b>${money(t.week_cost)}</b><small>按此估算每月约 ${money(t.projected_month)}</small></div>
      <div class="kpi"><span>${days} 天合计</span><b>${money(t.period_cost)}</b><small>${t.period_calls} 次调用</small></div>
      <div class="kpi blue"><span>${days} 天采集</span><b>${t.period_articles}</b><small>其中判为相关 ${t.period_relevant} 篇</small></div>
    </div>

    ${lim.daily_limit ? html`<section class="card"><div class="section-head"><h2>今日调用上限</h2>
        <span class="muted">${lim.today_calls} / ${lim.daily_limit} 次；超过后当天其余文章只用规则打标</span></div>
      <div class="meter ${pct >= 90 ? 'danger' : pct >= 70 ? 'warn' : ''}" role="meter" aria-valuenow="${lim.today_calls}" aria-valuemin="0" aria-valuemax="${lim.daily_limit}">
        <span style="width:${pct}%"></span></div></section>`
    : html`<div class="info-note">没有设置每日调用上限。可以在 <a href="#/llm">大模型配置</a> 里设置，防止异常情况下费用失控。</div>`}

    <section class="card viz-root">
      <div class="section-head"><h2>每日大模型费用（美元）</h2><span class="muted">悬停或用 Tab 键查看每天的数值</span></div>
      <div class="viz-box" id="costChart"></div>
      <details><summary class="muted small">查看数据表</summary><div class="table-wrap"><table>
        <thead><tr><th>日期</th><th>调用</th><th>失败</th><th>费用</th></tr></thead>
        <tbody>${[...data.days].reverse().map((d) => html`<tr><td class="mono small">${d.day}</td><td class="num">${d.llm_calls}</td>
          <td class="num">${d.llm_failures}</td><td class="num">${money(d.cost_usd)}</td></tr>`)}</tbody></table></div></details>
    </section>

    <section class="card viz-root">
      <div class="section-head"><h2>每日新采集文章</h2><span class="muted">青绿为判为相关、进入事件库的部分</span></div>
      ${legend([...articleSeries].reverse())}
      <div class="viz-box" id="articleChart"></div>
      <details><summary class="muted small">查看数据表</summary><div class="table-wrap"><table>
        <thead><tr><th>日期</th><th>新文章</th><th>判为相关</th><th>新事件</th></tr></thead>
        <tbody>${[...data.days].reverse().map((d) => html`<tr><td class="mono small">${d.day}</td><td class="num">${d.articles}</td>
          <td class="num">${d.relevant}</td><td class="num">${d.events}</td></tr>`)}</tbody></table></div></details>
    </section>

    <section>
      <div class="section-head"><h2>按模型</h2></div>
      ${data.by_model.length ? html`<div class="card flat" style="padding:0"><div class="table-wrap"><table>
        <thead><tr><th>模型</th><th>调用</th><th>失败</th><th>输入 token</th><th>缓存命中</th><th>输出 token</th><th>费用</th></tr></thead>
        <tbody>${data.by_model.map((x) => html`<tr><td>${x.model}</td><td class="num">${x.calls}</td><td class="num">${x.failures}</td>
          <td class="num">${x.tokens.input}</td><td class="num">${x.tokens.cache_read}</td><td class="num">${x.tokens.output}</td>
          <td class="num">${money(x.cost_usd)}</td></tr>`)}</tbody></table></div></div>`
      : html`<div class="card flat"><p class="muted">这段时间没有大模型调用。</p></div>`}
    </section>`);

  root.querySelectorAll('[data-days]').forEach((b) => b.addEventListener('click', () => navigate('usage', { days: b.dataset.days })));
  const draw = () => {
    if (!root.isConnected || root.dataset.route !== 'usage') return;
    columnChart(root.querySelector('#costChart'), data.days, [{ key: 'cost_usd', label: '费用', cls: 's-accent' }], { format: money });
    columnChart(root.querySelector('#articleChart'), series, articleSeries, { format: (v) => String(Math.round(v)), integer: true });
  };
  draw();
  redrawOnResize(draw);
}

