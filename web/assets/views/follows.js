import { api, can, country, raw, empty, html, industry, mount, options, state, toast, zh } from '../app.js';

const TYPES = { country: '国别', industry: '行业', risk_tag: '风险标签', project: '项目', event: '事件' };
const PREF = { major: '仅重大', all: '全部' };

function valueLabel(f, projects) {
  if (f.target_type === 'country') return country(f.target_value);
  if (f.target_type === 'industry') return industry(f.target_value);
  if (f.target_type === 'risk_tag') return zh('risk_tags', f.target_value);
  if (f.target_type === 'project') return projects.find((p) => String(p.id) === f.target_value)?.name || f.target_value;
  return `事件 #${f.target_value}`;
}

function valueOptions(type, projects) {
  const m = state.meta;
  if (type === 'country') return options(m.countries, '');
  if (type === 'industry') return options(m.industries, '');
  if (type === 'risk_tag') return options(m.risk_tags, '');
  if (type === 'project') return options(Object.fromEntries(projects.map((p) => [String(p.id), `${p.code} ${p.name}`])), '');
  return null;
}

export async function render(root) {
  const [follows, projects] = await Promise.all([api('/follows'), api('/projects')]);
  const grouped = Object.keys(TYPES).map((t) => [t, follows.filter((f) => f.target_type === t)]);
  mount(root, html`
    <div class="page-head"><div><h1>我的关注</h1><p>按对象管理订阅；「仅重大」只在高风险事件或机会信号时提醒。新事态才会再次提醒，旧闻新报不提醒。</p></div></div>
    ${can('analyst') ? html`<form class="card flat filters" id="addForm">
      <select name="target_type" id="typeSel" aria-label="关注类型">${options(TYPES, 'country')}</select>
      <span id="valueBox"><select name="target_value" aria-label="关注对象">${valueOptions('country', projects)}</select></span>
      <select name="pref" aria-label="提醒范围">${options(PREF, 'all')}</select>
      <button class="btn primary" type="submit">＋ 关注</button>
    </form>` : ''}
    ${follows.length ? html`<div class="grid-2">${grouped.filter(([, items]) => items.length).map(([t, items]) => html`
      <section class="card"><div class="section-head"><h2>${TYPES[t]}</h2><span class="muted">${items.length} 项</span></div>
        <div class="list">${items.map((f) => html`<div class="item" style="grid-template-columns:1fr auto auto;align-items:center">
          <span>${valueLabel(f, projects)}</span>
          <select data-pref="${f.id}" aria-label="提醒范围" ${can('analyst') ? '' : raw('disabled')}>${options(PREF, f.pref)}</select>
          ${can('analyst') ? html`<button class="btn sm ghost" type="button" data-del="${f.id}">取消关注</button>` : ''}</div>`)}</div></section>`)}</div>`
    : html`<div class="card">${empty('还没有关注任何对象', '关注国家、行业或风险标签后，相关新事件会以弱提醒推送到消息中心。')}</div>`}`);

  const form = root.querySelector('#addForm');
  if (!form) return;
  form.querySelector('#typeSel').addEventListener('change', (e) => {
    const opts = valueOptions(e.target.value, projects);
    form.querySelector('#valueBox').innerHTML = opts
      ? html`<select name="target_value" aria-label="关注对象">${opts}</select>`.s
      : html`<input name="target_value" placeholder="事件编号" aria-label="事件编号" />`.s;
  });
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(form));
    if (!body.target_value) { toast('请选择关注对象', 'error'); return; }
    try { await api('/follows', { method: 'POST', body }); toast('已关注'); render(root); } catch (err) { toast(err.message, 'error'); }
  });
  root.querySelectorAll('[data-pref]').forEach((s) => s.addEventListener('change', async () => {
    const f = follows.find((x) => String(x.id) === s.dataset.pref);
    await api('/follows', { method: 'POST', body: { ...f, pref: s.value } });
    toast('已更新');
  }));
  root.querySelectorAll('[data-del]').forEach((b) => b.addEventListener('click', async () => {
    await api(`/follows/${b.dataset.del}`, { method: 'DELETE' });
    render(root);
  }));
}
