import { api, can, country, dataBadge, empty, fmtDate, html, mount, sevBadge, tierBadge, tierVariant } from '../app.js';
import { decisionList } from './decisions.js';

function item(i) {
  return html`
    <article class="item ${tierVariant(i.tier)}">
      <div class="meta">${tierBadge(i.tier)}${i.is_new ? html`<span class="badge brand">今日新增</span>` : ''}
        <span>项目 ${i.project.code} · ${i.project.name}</span>${dataBadge(i.event.data_status)}</div>
      <h3>${i.tier === 'direct_verified' ? i.event.title : i.question}</h3>
      <div class="meta">${sevBadge(i.event.severity)}<span>${country(i.event.country)} · ${fmtDate(i.event.event_date)}</span>
        ${i.tier === 'direct_verified' ? '' : html`<a href="#/events?id=${i.event.id}">${i.event.title}</a>`}</div>
      ${i.tier === 'direct_verified'
        ? html`<div class="small"><span class="muted">关系证据：</span>${i.relation_evidence.map((e) => e.detail).join('；')}</div>
          <div class="small"><span class="muted">业务受扰：</span>${i.disruption_evidence?.detail || '—'}</div>`
        : i.missing.length ? html`<div class="small"><span class="muted">还缺的证据：</span>${i.missing.join('、')}</div>` : ''}
      ${i.tier === 'pending' && can('analyst') ? html`<div class="actions"><a class="btn sm primary" href="#/assess?project_id=${i.project.id}&event_id=${i.event.id}">发起研判</a></div>` : ''}
    </article>`;
}

export async function render(root) {
  const [b, published] = await Promise.all([api('/brief/daily'), api('/v1/decisions?publication=published&limit=20')]);
  const direct = published.filter((d) => d.status === 'published' && d.review?.outcome === 'confirmed');
  const legacy = b.direct.filter((i) => !direct.some((d) => d.project.id === i.project.id && d.event.id === i.event.id));
  const hour = new Date().getHours();
  const greet = hour < 11 ? '早上好' : hour < 18 ? '下午好' : '晚上好';
  mount(root, html`
    <section class="card hero">
      <div>
        <span class="eyebrow">早间简报 · ${fmtDate(b.generated_at, true)}</span>
        <h1>${greet}，先看与你项目有关的变化</h1>
        <p>只汇总 ${b.project_count} 个在管项目的已登记依赖和仍需核实的信号，按「需核实的业务问题」排序。历史案例不作为今日新告警。</p>
      </div>
      <div class="actions"><a class="btn" href="#/workspace">今日巡检</a><a class="btn" href="#/monitor">项目风险监控 →</a></div>
    </section>

    <div class="kpis">
      <div class="kpi amber"><span>待核实</span><b>${b.pending.length}</b><small>项目关系尚缺关键证据，优先处理</small></div>
      <div class="kpi blue"><span>值得观察</span><b>${b.watch.length}</b><small>依赖或行业相似，不触发处置</small></div>
      <div class="kpi red"><span>近期已发布直接影响</span><b>${direct.length}</b><small>最近 20 条发布记录</small></div>
      <div class="kpi"><span>无新变化</span><b>${b.no_change.length}</b><small>24 小时内没有新增项目级关系</small></div>
    </div>

    <section>
      <div class="section-head"><h2>待核实</h2><span class="muted">按业务问题排序；空间相近只提出问题，不形成结论</span></div>
      ${b.pending.length ? html`<div class="list">${b.pending.map(item)}</div>`
        : html`<div class="card flat">${empty('没有待核实的关系', '当前事件没有命中任何项目依赖的名称。依赖登记得越具体，这里越有用。', { href: '#/projects', label: '去完善项目依赖' })}</div>`}
    </section>

    ${direct.length ? html`<section>
      <div class="section-head"><h2>已发布直接影响</h2><span class="muted">查看人工核验和证据</span></div>
      ${decisionList(direct)}</section>` : ''}

    ${legacy.length ? html`<section>
      <div class="section-head"><h2>原有核验记录</h2><span class="muted">保留此前记录的关系证据和受扰情况</span></div>
      <div class="list">${legacy.map(item)}</div>
    </section>` : ''}

    <section>
      <div class="section-head"><h2>值得观察</h2><span class="muted">弱提醒 · 近 7 天</span></div>
      ${b.watch.length ? html`<div class="list">${b.watch.map(item)}</div>`
        : html`<div class="card flat"><p class="muted">近 7 天没有新的间接关联。</p></div>`}
    </section>

    <section>
      <div class="section-head"><h2>无新变化</h2><span class="muted">只记录「无新变化」，不重复展示历史背景</span></div>
      ${b.no_change.length ? html`<div class="chips">${b.no_change.map((p) => html`<a class="chip" href="#/project-home?id=${p.id}">${p.code} · ${p.name}</a>`)}</div>`
        : html`<p class="muted">所有项目今天都有新变化。</p>`}
    </section>

    <section class="card">
      <div class="section-head"><h2>与昨日相比</h2><span class="muted">这里只呈现变化，不把旧事件重新包装成今日提醒</span></div>
      <div class="compare">
        <div><b>${b.compare.new_pending}</b><span>新增待核实问题</span></div>
        <div><b>${direct.filter((d) => Date.now() - new Date(d.updated_at).getTime() < 86400000).length}</b><span>近 24 小时发布的直接影响</span></div>
        <div><b>${b.compare.history_into_today}</b><span>历史案例进入今日告警</span></div>
      </div>
    </section>`);
}
