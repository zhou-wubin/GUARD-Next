import { api, badge, closeDrawer, country, html, mount, openDrawer, options, raw, state, toast } from '../admin.js';
import { renderSettings } from './settings-form.js';

const TOPICS = { tax: '税务', law: '法律', labor: '用工', customs: '海关' };

function edit(root, row = {}) {
  const drawer = openDrawer(row.id ? '编辑专业资料' : '录入专业资料', html`
    <form class="form" id="knowledgeForm">
      <div class="row-2">
        <label class="field"><span>国家</span><select name="country" required>${options(state.meta.countries, row.country || '', {blank:'选择国家'})}</select></label>
        <label class="field"><span>主题</span><select name="topic">${options(TOPICS, row.topic || 'tax')}</select></label>
      </div>
      <label class="field"><span>法规或文件名称</span><input name="title" value="${row.title || ''}" required maxlength="240" /></label>
      <div class="row-2">
        <label class="field"><span>发布机关</span><input name="authority" value="${row.authority || ''}" required maxlength="160" /></label>
        <label class="field"><span>条款或版本</span><input name="reference" value="${row.reference || ''}" required maxlength="160" /></label>
      </div>
      <label class="field"><span>资料类型</span><select name="source_type">${options({official:'公开官方资料',internal:'本地内部资料（分析师及以上）'}, row.source_type || 'official')}</select></label>
      <label class="field"><span>原文链接</span><input name="url" type="url" value="${row.url || ''}" maxlength="1200" placeholder="https://" /></label>
      <div class="row-2">
        <label class="field"><span>生效日期</span><input name="effective_from" type="date" value="${row.effective_from || ''}" /></label>
        <label class="field"><span>适用截止日</span><input name="effective_to" type="date" value="${row.effective_to || ''}" /></label>
      </div>
      <label class="field"><span>条款原文或注明来源的摘要</span><textarea name="body" rows="7" minlength="20" maxlength="24000" required>${row.body || ''}</textarea></label>
      <label class="inline-check"><input name="active" type="checkbox" ${row.active === false ? '' : raw('checked')} /> 纳入问答检索</label>
      <p class="form-error" role="alert" hidden></p>
      <div><button type="submit" class="btn primary">保存资料</button></div>
    </form>`);
  const form = drawer.querySelector('form');
  const url = form.elements.url;
  const sync = () => { url.required = form.elements.source_type.value === 'official'; };
  form.elements.source_type.addEventListener('change', sync);
  sync();
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form));
    const button = event.submitter;
    const error = form.querySelector('.form-error');
    button.disabled = true;
    error.hidden = true;
    try {
      await api(row.id ? '/admin/knowledge/' + row.id : '/admin/knowledge', {
        method: row.id ? 'PUT' : 'POST',
        body: { ...values, active: form.elements.active.checked, effective_from: values.effective_from || null,
          effective_to: values.effective_to || null },
      });
      closeDrawer();
      toast('资料已保存');
      if (root.dataset.route === 'knowledge') await render(root);
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
    } finally {
      button.disabled = false;
    }
  });
}

const KIND = { guide: '国别指南', tax_guide: '税收指南', statute: '法规原文', gazette: '公报', other: '其他' };
const REVIEW = { ok: ['有效', 'brand'], due_soon: ['30 天内到期', 'amber'], overdue: ['已过期', 'red'], unplanned: ['未安排', ''] };

function reviewBadge(item) {
  const [label, variant] = REVIEW[item.status] || REVIEW.unplanned;
  return badge(label, variant);
}

function reviewSection(data) {
  const counts = data.summary.counts;
  const attention = counts.overdue + counts.due_soon;
  return html`<section class="card" id="reviewSection">
    <div class="section-head"><h2>复审</h2>
      <span class="muted">${attention ? html`<b style="color:var(--amber)">${attention} 份需要复核</b> · ` : ''}间隔 ${data.interval_days} 天 · 已过期 ${counts.overdue} · 未安排 ${counts.unplanned}</span></div>
    <div class="table-wrap"><table>
      <thead><tr><th>资料</th><th>国家</th><th>发布</th><th>最近复核</th><th>下次复核</th><th>状态</th><th></th></tr></thead>
      <tbody>${data.items.map((item) => html`<tr>
        <td><b>${item.title}</b><div class="small muted">${KIND[item.kind] || item.kind}</div></td>
        <td>${country(item.country)}</td><td class="small" style="white-space:nowrap">${item.published_on || '—'}</td>
        <td class="small" style="white-space:nowrap">${item.reviewed_at || '未复核'}${item.reviewed_by ? ` · ${item.reviewed_by}` : ''}</td>
        <td class="small" style="white-space:nowrap">${item.due || '—'}</td>
        <td>${reviewBadge(item)}</td>
        <td><button class="btn sm" data-review="${item.document_id}" data-title="${item.title}">标记已复核</button></td>
      </tr>`)}</tbody></table></div>
  </section>`;
}

function openReview(root, documentId, title) {
  const next = new Date(Date.now() + 365 * 86400000).toISOString().slice(0, 10);
  const drawer = openDrawer(`复核：${title}`, html`<form class="form" id="reviewForm">
      <label class="field"><span>下次复核日期</span><input name="next_review_at" type="date" value="${next}" required /></label>
      <label class="field"><span>复核说明（可选）</span><textarea name="note" rows="3" placeholder="例如：核对过最新修订版，税率未变"></textarea></label>
      <p class="form-error" role="alert" hidden></p>
      <div><button class="btn primary" type="submit">保存复核</button></div>
    </form>`);
  const form = drawer.querySelector('#reviewForm');
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const error = form.querySelector('.form-error');
    error.hidden = true;
    const values = Object.fromEntries(new FormData(form));
    try {
      await api(`/admin/knowledge/${documentId}/review`, { method: 'POST', body: values });
      closeDrawer();
      toast('已记录复核');
      await render(root);
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
    }
  });
}

function topicCell(cell) {
  if (!cell.sections && !cell.cards) return html`<span class="muted">·</span>`;
  const variant = cell.sections >= 100 ? 'brand' : cell.sections >= 20 ? 'blue' : 'amber';
  return html`<span class="badge ${variant}">${cell.sections} 段</span>${cell.cards ? html` <span class="small muted">${cell.cards} 卡</span>` : ''}`;
}

function matrix(data) {
  const { countries, topics, cells } = data.coverage;
  return html`<div class="table-wrap"><table>
    <thead><tr><th>国别</th>${topics.map((topic) => html`<th>${TOPICS[topic]}</th>`)}<th>文档</th></tr></thead>
    <tbody>${countries.map(([iso, zh]) => {
      const row = cells[iso];
      return html`<tr><td><b>${zh}</b> <span class="muted small mono">${iso}</span></td>
        ${topics.map((topic) => html`<td class="num">${topicCell(row.cells[topic])}</td>`)}
        <td class="num">${row.documents}</td></tr>`;
    })}</tbody></table></div>`;
}

function documentRow(row) {
  const link = /^https?:\/\//i.test(row.url)
    ? html`<a href="${row.url}" target="_blank" rel="noopener noreferrer">原文</a>` : '';
  return html`<tr><td><b>${row.title}</b><div class="small muted">${row.version || '未标版本'}${link ? html` · ` : ''}${link}</div></td>
    <td>${country(row.country)}</td>
    <td>${badge(KIND[row.kind] || row.kind, row.kind === 'statute' ? 'blue' : '')}</td>
    <td class="num">${row.pages || '—'}</td><td class="num">${row.sections}</td>
    <td class="small">${row.published_on || '未登记'}</td></tr>`;
}

export async function render(root) {
  // 覆盖率接口是后加的：旧实例上会 404/422，这时只降级，不要让整页打不开
  const [clauses, stats, reviews] = await Promise.allSettled([
    api('/admin/knowledge'), api('/admin/knowledge/overview'), api('/admin/knowledge/reviews')]);
  if (clauses.status === 'rejected') throw clauses.reason;
  const rows = clauses.value;
  if (stats.status === 'rejected') {
    mount(root, html`<header class="page-head"><div><h1>专业知识库</h1>
      <p>收录法规、政策和官方指引。</p></div>
      <div class="right"><button class="btn primary" id="addKnowledge">录入资料</button></div></header>
      <div class="rule-note"><b>覆盖率看板暂不可用：</b>${stats.reason?.message || '接口未就绪'}。请重启服务（<code>./start-local.sh</code>）后刷新。</div>`);
    root.querySelector('#addKnowledge').addEventListener('click', () => edit(root));
    return;
  }
  const overview = stats.value;
  const t = overview.totals;
  mount(root, html`<header class="page-head"><div><h1>专业知识库</h1>
    <p>收录法规、政策和官方指引。原始文档切段入库后可引用到页；人工条目按条款录入。</p></div>
    <div class="right"><a href="/team#/ask" class="btn">打开专业问答</a><button class="btn primary" id="addKnowledge">录入资料</button></div></header>

    <div class="kpis">
      <div class="kpi brand"><span>资料文档</span><b>${t.documents}</b><small>其中法规原文 ${t.statutes} 份</small></div>
      <div class="kpi"><span>可检索段落</span><b>${t.sections}</b><small>约 ${Math.round(t.chars / 10000)} 万字</small></div>
      <div class="kpi blue"><span>人工条目</span><b>${t.clauses}</b><small>按条款录入、可复核</small></div>
      <div class="kpi ${Object.values(overview.topics).includes(0) ? 'amber' : ''}"><span>覆盖国别</span><b>${overview.coverage.countries.filter(([iso]) => overview.coverage.cells[iso].documents).length} / 12</b><small>12 个重点国</small></div>
    </div>

    <section class="card">
      <div class="section-head"><h2>覆盖率</h2><span class="muted">段 = 从原文切出的可检索片段；卡 = 人工条目；· 表示空缺</span></div>
      ${matrix(overview)}
      <p class="small muted" style="margin-top:8px">颜色越深段落越多。段数少不等于没资料，但说明这个主题在现有文档里只有零星几节，回答会更容易缺证据。</p>
    </section>

    <section class="card">
      <div class="section-head"><h2>向量检索</h2><span class="muted">local 用本机模型，资料不出机器；api 会把问题与片段发给服务商</span></div>
      <p class="small">${overview.embedding.provider === 'off'
        ? '当前未开启，检索使用 BM25 词面匹配。'
        : html`方式 <b>${overview.embedding.provider}</b> · 模型 <b>${overview.embedding.model}</b> · 已生成向量
          <b>${overview.embedding.sections}</b> / ${overview.embedding.total} 段`}</p>
      <div id="embeddingSettings"></div>
    </section>

    <section class="card">
      <div class="section-head"><h2>已入库文档 ${overview.documents.length} 份</h2><span class="muted">同一份文件按内容哈希去重</span></div>
      ${overview.documents.length ? html`<div class="table-wrap"><table>
        <thead><tr><th>资料</th><th>国家</th><th>类型</th><th>页数</th><th>段落</th><th>发布</th></tr></thead>
        <tbody>${overview.documents.map(documentRow)}</tbody></table></div>`
        : html`<p class="muted">还没有导入文档。用 <code>qianshao knowledge-ingest</code> 导入。</p>`}
    </section>

    ${reviews.status === 'fulfilled' ? reviewSection(reviews.value) : ''}

    <section class="card">
      <div class="section-head"><h2>人工条目 ${rows.length} 条</h2><span class="muted">按条款录入，回答时优先级高于原文段落</span></div>
      ${rows.length ? html`<div class="table-wrap"><table>
        <thead><tr><th>资料</th><th>国家</th><th>主题</th><th>生效日期</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>${rows.map((row) => html`<tr><td><b>${row.title}</b><div class="small muted">${row.authority} · ${row.reference}</div></td>
          <td>${country(row.country)}</td><td>${TOPICS[row.topic]}</td><td>${row.effective_from || '未登记'}</td>
          <td>${row.active ? badge('已纳入', 'brand') : badge('未启用')}</td><td><button class="btn sm" data-edit="${row.id}">编辑</button></td></tr>`)}</tbody>
        </table></div>` : html`<p class="muted">尚未录入人工条目。</p>`}
    </section>`);
  await renderSettings(root.querySelector('#embeddingSettings'), 'embedding');
  root.querySelectorAll('[data-review]').forEach((button) => button.addEventListener('click',
    () => openReview(root, button.dataset.review, button.dataset.title)));
  root.querySelector('#addKnowledge').addEventListener('click', () => edit(root));
  root.querySelectorAll('[data-edit]').forEach((button) => button.addEventListener('click', async () => {
    try { edit(root, await api('/admin/knowledge/' + button.dataset.edit)); }
    catch (error) { toast(error.message, 'error'); }
  }));
}
