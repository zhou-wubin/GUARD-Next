import { api, closeDrawer, country, html, mount, navigate, openDrawer, options, raw, state, toast } from '../admin.js';

let data = null;
const edits = new Map(); // `${group}|${key}` -> { added: [], removed: Set }

const editKey = (g, k) => `${g}|${k}`;
function editOf(group, item) {
  const id = editKey(group, item.key);
  if (!edits.has(id)) edits.set(id, { added: [...item.added], removed: new Set(item.removed.map((t) => t.toLowerCase())) });
  return edits.get(id);
}
function dirty(group, item) {
  const e = edits.get(editKey(group, item.key));
  if (!e) return false;
  const removed = [...e.removed].sort().join('\n');
  return e.added.join('\n') !== item.added.join('\n') || removed !== item.removed.map((t) => t.toLowerCase()).sort().join('\n');
}

function entryCard(group, item) {
  const e = editOf(group, item);
  const isDirty = dirty(group, item);
  return html`<article class="card term-card ${isDirty ? 'dirty' : ''}" data-key="${item.key}">
    <div class="badges"><h3>${item.label}</h3>${item.label !== item.key ? html`<span class="muted small mono">${item.key}</span>` : ''}
      ${item.is_new ? html`<span class="badge opp">后台新增</span>` : item.modified ? html`<span class="badge amber">已修改</span>` : ''}
      ${isDirty ? html`<span class="badge red">未保存</span>` : ''}</div>
    ${item.default.length ? html`<div class="term-row"><span class="muted small">默认词（点击可移除 / 恢复）</span>
      <div class="chips">${item.default.map((t) => html`<button type="button" class="chip term ${e.removed.has(t.toLowerCase()) ? 'removed' : ''}" data-toggle="${t}">${t}</button>`)}</div></div>` : ''}
    <div class="term-row"><span class="muted small">新增词</span>
      <div class="chips">${e.added.length ? e.added.map((t) => html`<span class="chip term added">${t}<button type="button" data-drop="${t}" aria-label="删除 ${t}">✕</button></span>`) : html`<span class="muted small">无</span>`}</div></div>
    <div class="term-add"><input placeholder="添加词条，多个用逗号分隔" aria-label="添加词条" /><button class="btn sm" type="button" data-add>添加</button></div>
    <div class="actions" style="display:flex;gap:8px">
      <button class="btn sm primary" type="button" data-save ${isDirty ? '' : raw('disabled')}>保存</button>
      ${isDirty ? html`<button class="btn sm ghost" type="button" data-discard>放弃修改</button>` : ''}
      ${item.modified ? html`<button class="btn sm ghost danger" type="button" data-restore>${item.is_new ? '删除此条目' : '恢复默认'}</button>` : ''}
    </div></article>`;
}

function renderList(root, group, filter = '') {
  const g = data.groups.find((x) => x.group === group);
  const q = filter.trim().toLowerCase();
  const items = g.items.filter((i) => !q || i.label.toLowerCase().includes(q) || i.key.toLowerCase().includes(q)
    || i.effective.some((t) => t.toLowerCase().includes(q)));
  const list = root.querySelector('#termList');
  mount(list, html`
    <div class="section-head"><h2>${g.label}</h2><span class="muted">${g.help}</span>
      <div class="right">${g.can_add ? html`<button class="btn sm primary" type="button" id="newEntry">＋ 新增${group === 'place' ? '地名' : '机构'}</button>` : ''}</div></div>
    ${items.length ? html`<div class="term-grid">${items.map((i) => entryCard(group, i))}</div>` : html`<p class="muted">没有匹配的条目。</p>`}`);
  list.querySelector('#newEntry')?.addEventListener('click', () => newEntry(root, group));
}

function newEntry(root, group) {
  const isPlace = group === 'place';
  const el = openDrawer(isPlace ? '新增地名' : '新增机构', html`<form class="form" id="entryForm">
      <label class="field"><span>${isPlace ? '标准名称（英文，用于归一和聚类）' : '统一名称'}</span><input name="key" required placeholder="${isPlace ? '如 Moatize' : '如 China Energy Engineering'}" /></label>
      ${isPlace ? html`<div class="row-2">
        <label class="field"><span>中文名</span><input name="zh" placeholder="如 莫阿蒂泽" /></label>
        <label class="field"><span>所属国家</span><select name="country" required>${options(state.meta.countries, '', { blank: '请选择' })}</select></label></div>` : ''}
      <label class="field"><span>${isPlace ? '其他写法（逗号分隔，可留空）' : '各种写法（逗号分隔，至少一种）'}</span>
        <input name="terms" placeholder="${isPlace ? '如 Moatize district, 莫阿蒂泽区' : '如 CEEC, 中国能建, China Energy'}" /></label>
      <p class="form-error" id="formError" hidden></p></form>`,
  { foot: html`<button class="btn" type="button" data-close>取消</button><button class="btn primary" type="submit" form="entryForm">保存</button>` });
  el.querySelector('#entryForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    const terms = (f.terms || '').split(/[,，\n]/).map((t) => t.trim()).filter(Boolean);
    try {
      data = await api(`/admin/taxonomy/${group}`, { method: 'POST',
        body: { key: f.key, terms, meta: isPlace ? { country: f.country, zh: f.zh } : null } });
      toast('已新增，立即生效');
      closeDrawer();
      renderList(root, group, root.querySelector('#termFilter').value);
    } catch (err) { const box = el.querySelector('#formError'); box.textContent = err.message; box.hidden = false; }
  });
}

function bindList(root, group) {
  const list = root.querySelector('#termList');
  list.addEventListener('click', async (ev) => {
    const card = ev.target.closest('.term-card');
    if (!card) return;
    const g = data.groups.find((x) => x.group === group);
    const item = g.items.find((i) => i.key === card.dataset.key);
    const e = editOf(group, item);
    const rerender = () => { card.outerHTML = entryCard(group, item).s; };
    if (ev.target.closest('[data-toggle]')) {
      const t = ev.target.closest('[data-toggle]').dataset.toggle.toLowerCase();
      if (e.removed.has(t)) e.removed.delete(t); else e.removed.add(t);
      rerender();
    } else if (ev.target.closest('[data-drop]')) {
      e.added = e.added.filter((t) => t !== ev.target.closest('[data-drop]').dataset.drop);
      rerender();
    } else if (ev.target.closest('[data-add]')) {
      const input = card.querySelector('.term-add input');
      const terms = input.value.split(/[,，\n]/).map((t) => t.trim()).filter(Boolean);
      e.added = [...new Set([...e.added, ...terms])];
      rerender();
    } else if (ev.target.closest('[data-discard]')) {
      edits.delete(editKey(group, item.key));
      rerender();
    } else if (ev.target.closest('[data-save]')) {
      const removed = item.default.filter((t) => e.removed.has(t.toLowerCase()));
      try {
        data = await api(`/admin/taxonomy/${group}/${encodeURIComponent(item.key)}`, { method: 'PUT', body: { added: e.added, removed } });
        edits.delete(editKey(group, item.key));
        toast('已保存，立即生效');
        renderList(root, group, root.querySelector('#termFilter').value);
        renderTabs(root, group);
      } catch (err) { toast(err.message, 'error'); }
    } else if (ev.target.closest('[data-restore]')) {
      if (!confirm(item.is_new ? `删除「${item.label}」？` : `「${item.label}」恢复为默认词条？`)) return;
      data = await api(`/admin/taxonomy/${group}/${encodeURIComponent(item.key)}`, { method: 'DELETE' });
      edits.delete(editKey(group, item.key));
      toast(item.is_new ? '已删除' : '已恢复默认');
      renderList(root, group, root.querySelector('#termFilter').value);
      renderTabs(root, group);
    }
  });
  list.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' && ev.target.matches('.term-add input')) { ev.preventDefault(); ev.target.closest('.term-card').querySelector('[data-add]').click(); }
  });
}

function renderTabs(root, group) {
  mount(root.querySelector('#termTabs'), html`${data.groups.map((g) => html`<button type="button" role="tab" data-group="${g.group}"
    class="${g.group === group ? 'active' : ''}" aria-selected="${g.group === group}">${g.label}${g.modified ? html` <span class="badge amber">${g.modified}</span>` : ''}</button>`)}`);
}

function tryResult(r) {
  const l = r.labels;
  return html`<div class="try-result">
    <dl class="kv">
      <dt>判断</dt><dd>${l.relevant ? html`<b style="color:var(--brand)">相关</b>` : '不相关'} · ${l.kind === 'opportunity' ? '机会信号' : '风险事件'} · ${state.meta.severity[l.severity]}</dd>
      <dt>国家</dt><dd>${l.countries.map(country).join('、') || '未识别'}</dd>
      <dt>行业</dt><dd>${state.meta.industries[l.industry]?.zh || l.industry}</dd>
      <dt>风险标签</dt><dd>${l.risk_tags.map((t) => state.meta.risk_tags[t]).join('、') || '—'}</dd>
      <dt>机构</dt><dd>${l.organizations.join('、') || '—'}</dd>
      <dt>涉中资</dt><dd>${l.china_related ? '是' : '否'}</dd>
    </dl>
    <h4 style="margin:10px 0 4px">命中的词</h4>
    ${Object.keys(r.hits).length ? html`<ul class="plain small">${Object.entries(r.hits).map(([g, list]) => html`<li><b>${g}</b>：${list.join('；')}</li>`)}</ul>`
      : html`<p class="muted small">没有命中任何词条。</p>`}
    <p class="muted small">风险标签需要标题命中（权重 3）或正文命中 2 次以上才生效；相关性还要求识别出非洲国家。</p></div>`;
}

export async function render(root, params) {
  data = await api('/admin/taxonomy');
  edits.clear();
  const group = data.groups.some((g) => g.group === params.group) ? params.group : 'risk_tag';
  const modified = data.groups.reduce((n, g) => n + g.modified, 0);
  mount(root, html`
    <div class="page-head"><div><h1>标签体系</h1><p>规则打标用的关键词。这里只改关键词，不增删标签类别；地名、机构可以新增。保存后立即生效，worker 下次采集前自动加载。</p></div>
      <div class="right"><button class="btn" type="button" id="rebuildBtn">用新词典重建事件（零成本）</button></div></div>
    <div class="info-note">已修改 ${modified} 个条目。改动只影响之后处理的文章；已入库的文章用右上角按钮重建（不调用大模型、不花钱）。
      <details style="margin-top:6px"><summary>词条写法</summary><ul class="plain">${data.syntax.map((t) => html`<li>${t}</li>`)}</ul></details></div>

    <section class="card">
      <div class="section-head"><h2>试一试</h2><span class="muted">粘贴一条新闻，看当前词典会打出什么标签、命中了哪些词</span></div>
      <form class="form" id="tryForm">
        <label class="field"><span>标题</span><input name="title" required placeholder="如 Gunmen attack Chinese-run gold mine in Ituri" /></label>
        <label class="field"><span>正文（可选）</span><textarea name="body"></textarea></label>
        <div style="display:flex;gap:8px;align-items:end;flex-wrap:wrap">
          <label class="field" style="min-width:220px"><span>信源默认国家（可选）</span><select name="country_hint">${options(state.meta.countries, '', { blank: '无' })}</select></label>
          <button class="btn primary" type="submit">试一试</button></div>
      </form>
      <div id="tryResult"></div>
    </section>

    <div class="tabs" role="tablist" id="termTabs"></div>
    <input class="term-filter" id="termFilter" placeholder="搜索条目或词条" aria-label="搜索条目或词条" />
    <section id="termList"></section>`);

  renderTabs(root, group);
  renderList(root, group);
  bindList(root, group);
  root.querySelector('#termTabs').addEventListener('click', (e) => {
    const b = e.target.closest('[data-group]');
    if (b) navigate('taxonomy', { group: b.dataset.group });
  });
  root.querySelector('#termFilter').addEventListener('input', (e) => renderList(root, group, e.target.value));
  root.querySelector('#tryForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const r = await api('/admin/taxonomy/try', { method: 'POST', body: Object.fromEntries(new FormData(e.target)) });
      mount(root.querySelector('#tryResult'), tryResult(r));
    } catch (err) { toast(err.message, 'error'); }
  });
  root.querySelector('#rebuildBtn').addEventListener('click', async () => {
    try {
      const p = await api('/admin/relabel/preview', { method: 'POST', body: { use_llm: false } });
      if (!confirm(`用新词典重建：处理 ${p.articles} 篇文章、重建 ${p.events_rebuilt} 个事件，保留 ${p.events_protected} 个人工核验 / 样例事件。`
        + '已有的大模型标签照旧保留，不调用大模型、不花钱。继续？')) return;
      const res = await api('/admin/relabel', { method: 'POST', body: { use_llm: false } });
      if (!res.started) { toast(res.message, 'error'); return; }
      toast('已开始重建，进度在「采集与任务」');
      navigate('tasks');
    } catch (err) { toast(err.message, 'error'); }
  });
}
