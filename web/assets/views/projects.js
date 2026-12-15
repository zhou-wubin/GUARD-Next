import {
  api, can, closeDrawer, country, dataBadge, empty, html, industry, mount, navigate, openDrawer, options, segment, state, toast, zh,
} from '../app.js';
import { listPreview, pageLinks, pageNumber } from '../lists.js';

const STATUS = { operating: '在营', construction: '在建', prospect: '拟投' };

function depRow(d = {}) {
  const m = state.meta;
  return html`<div class="repeat-row" data-dep style="grid-template-columns:120px 1fr 1fr 110px auto">
    <select name="kind" aria-label="依赖类型">${options(m.dependency_kinds, d.kind || 'site')}</select>
    <input name="name" placeholder="名称，如：科卢韦齐—卢本巴希外运路线" value="${d.name || ''}" />
    <input name="aliases" placeholder="别名 / 外文名，逗号分隔" value="${(d.aliases || []).join(', ')}" />
    <select name="mechanism" aria-label="影响机制">${options(m.mechanisms, d.mechanism || '', { blank: '机制（可选）' })}</select>
    <button class="btn sm ghost" type="button" data-remove aria-label="删除">✕</button></div>`;
}

function projectForm(p = {}) {
  const m = state.meta;
  const segs = m.industries[p.industry || 'mining']?.segments || {};
  const subs = m.industries[p.industry || 'mining']?.subtypes || {};
  return html`<form class="form" id="projectForm">
    <div class="row-2">
      <label class="field"><span>项目编号</span><input name="code" required value="${p.code || ''}" placeholder="如 M1" /></label>
      <label class="field"><span>项目名称</span><input name="name" required value="${p.name || ''}" /></label>
    </div>
    <div class="row-3">
      <label class="field"><span>国家</span><select name="country" required>${options(m.countries, p.country, { blank: '请选择' })}</select></label>
      <label class="field"><span>行业</span><select name="industry" id="industrySel">${options(m.industries, p.industry || 'mining')}</select></label>
      <label class="field"><span>状态</span><select name="status">${options(STATUS, p.status || 'operating')}</select></label>
    </div>
    <div class="row-3">
      <label class="field"><span>环节</span><select name="segment" id="segmentSel">${options(segs, p.segment, { blank: '—' })}</select></label>
      <label class="field"><span>矿种 / 作物</span><select name="subtype" id="subtypeSel">${options(subs, p.subtype, { blank: '—' })}</select></label>
      <label class="field"><span>负责人</span><input name="owner" value="${p.owner || ''}" /></label>
    </div>
    <div class="row-2">
      <label class="field"><span>省 / 州</span><input name="region" value="${p.region || ''}" /></label>
      <label class="field"><span>具体位置</span><input name="location" value="${p.location || ''}" /></label>
    </div>
    <div class="field"><span>项目依赖</span>
      <div class="info-note">依赖越具体，自动匹配越准：报道中出现依赖名称或别名 → 生成「待核实」；依赖的影响机制与事件相同 → 「间接关联」。
        别名请填报道里可能出现的写法（英文、法文、缩写），太短的名称（少于 3 个字母）会被忽略。</div>
      <div class="repeat" id="depRows">${(p.dependencies || []).length ? p.dependencies.map(depRow) : depRow()}</div>
      <div><button class="btn sm" type="button" id="addDep">＋ 添加依赖</button></div>
    </div>
    <label class="field"><span>备注</span><textarea name="note">${p.note || ''}</textarea></label>
    <p class="form-error" id="formError" hidden></p>
  </form>`;
}

function openForm(p) {
  const editing=Boolean(p?.id);
  const el = openDrawer(editing ? `编辑项目 ${p.code}` : '新增项目', projectForm(p || {}), {
    foot: html`${editing ? html`<button class="btn danger" type="button" id="deleteBtn">删除项目</button>` : ''}
      <button class="btn" type="button" data-close>取消</button><button class="btn primary" type="submit" form="projectForm">保存</button>`,
  });
  const form = el.querySelector('#projectForm');
  const rows = form.querySelector('#depRows');
  form.querySelector('#industrySel').addEventListener('change', (e) => {
    const ind = state.meta.industries[e.target.value];
    form.querySelector('#segmentSel').innerHTML = options(ind.segments, '', { blank: '—' }).s;
    form.querySelector('#subtypeSel').innerHTML = options(ind.subtypes, '', { blank: '—' }).s;
  });
  form.querySelector('#addDep').addEventListener('click', () => rows.insertAdjacentHTML('beforeend', depRow().s));
  rows.addEventListener('click', (e) => { if (e.target.closest('[data-remove]')) e.target.closest('[data-dep]').remove(); });
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = new FormData(form);
    const body = Object.fromEntries(['code', 'name', 'country', 'industry', 'status', 'segment', 'subtype', 'owner', 'region', 'location', 'note'].map((k) => [k, String(f.get(k) || '').trim()]));
    body.followed = editing ? p.followed : true;
    body.dependencies = [...rows.querySelectorAll('[data-dep]')].map((r) => ({
      kind: r.querySelector('[name=kind]').value,
      name: r.querySelector('[name=name]').value.trim(),
      aliases: r.querySelector('[name=aliases]').value.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
      mechanism: r.querySelector('[name=mechanism]').value,
    })).filter((d) => d.name);
    try {
      await api(editing ? `/projects/${p.id}` : '/projects', { method: editing ? 'PUT' : 'POST', body });
      toast('已保存，并已对当前事件重新匹配');
      closeDrawer();
      navigate('projects');
    } catch (err) {
      const box = form.querySelector('#formError');
      box.textContent = err.message; box.hidden = false;
    }
  });
  el.querySelector('#deleteBtn')?.addEventListener('click', async () => {
    if (!confirm(`删除项目 ${p.code}？关联的关系和提醒会一并删除，无法恢复。`)) return;
    await api(`/projects/${p.id}`, { method: 'DELETE' });
    toast('已删除');
    closeDrawer();
    navigate('projects');
  });
}

export async function render(root, params) {
  const projects = await api('/projects');
  const board=params.layout!=='list';
  const size = board?Math.max(1,projects.length):9;
  const page = Math.min(pageNumber(params.page), Math.max(1, Math.ceil(projects.length / size)));
  const visible = projects.slice((page - 1) * size, page * size);
  mount(root, html`
    <div class="page-head"><div><h1>项目管理</h1><p>登记在管和拟投项目及其依赖。没有项目台账，系统只能做国别 / 标签弱提醒。</p></div>
      <div class="right">${can('analyst') ? html`<button class="btn primary" id="newBtn" type="button">＋ 新增项目</button>` : ''}</div></div>
    <div class="guard-radar-viewbar" role="group" aria-label="团队项目视图"><button class="btn sm" type="button" data-layout="board" aria-pressed="${board}">状态看板</button><button class="btn sm" type="button" data-layout="list" aria-pressed="${!board}">项目列表</button></div>
    ${visible.length ? html`<div class="cards">${visible.map((p) => html`
      <article class="card">
        <div class="badges"><span class="eyebrow">${country(p.country)} · ${industry(p.industry)}${p.segment ? ' · ' + segment(p.industry, p.segment) : ''} · ${STATUS[p.status]}</span>${dataBadge(p.data_status)}</div>
        <h3 style="margin:4px 0 8px"><a href="#/project-home?id=${p.id}">${p.name}</a> <span class="muted mono">${p.code}</span></h3>
        ${p.dependencies.length ? listPreview(p.dependencies, (items) => html`<ul class="plain small">${items.map((d) => html`<li><span class="muted">${zh('dependency_kinds', d.kind)}：</span>${d.name}${d.aliases.length ? html` <span class="muted">（${d.aliases.join(' / ')}）</span>` : ''}</li>`)}</ul>`, { label: '查看更多依赖' })
          : html`<p class="small muted">还没有登记依赖。</p>`}
        <div class="badges" style="margin-top:10px">
          <a class="btn sm" href="#/atlas?c=${p.country}">国别研究</a>
          <a class="btn sm" href="#/radar?country=${p.country}&industry=${p.industry}">同国同行业商机</a>
          ${p.relation_counts.direct_verified ? html`<span class="badge red">已核实 ${p.relation_counts.direct_verified}</span>` : ''}
          ${p.relation_counts.pending ? html`<span class="badge amber">待核实 ${p.relation_counts.pending}</span>` : ''}
          ${p.relation_counts.indirect ? html`<span class="badge blue">间接 ${p.relation_counts.indirect}</span>` : ''}
          ${can('analyst') ? html`<button class="btn sm" type="button" data-edit="${p.id}" style="margin-left:auto">编辑</button>` : ''}</div>
      </article>`)}</div>`
    : html`<div class="card">${empty('还没有登记项目', '新增第一个项目，并登记它的作业地点、运输路线、服务商和合同对手方。')}</div>`}
    ${pageLinks('projects', params, page, size, projects.length)}`);
  if(board&&visible.length){const container=root.querySelector('.cards'),cards=[...container.children];container.className='guard-team-board';
    for(const [status,label]of Object.entries(STATUS)){const col=document.createElement('section');col.className='guard-project-column';const matched=visible.map((p,i)=>p.status===status?cards[i]:null).filter(Boolean);const title=document.createElement('h2');title.textContent=label+' · '+matched.length;col.append(title,...matched);if(!matched.length){const empty=document.createElement('p');empty.className='muted small';empty.textContent='暂无项目';col.append(empty);}container.append(col);}}
  root.querySelectorAll('[data-layout]').forEach(button=>button.addEventListener('click',()=>{const next={...params,layout:button.dataset.layout};delete next.page;delete next.create;delete next.from_event;delete next.id;navigate('projects',next);}));
  root.querySelector('#newBtn')?.addEventListener('click', () => openForm(null));
  root.querySelectorAll('[data-edit]').forEach((b) => b.addEventListener('click', () => openForm(projects.find((p) => String(p.id) === b.dataset.edit))));
  if (params.create === '1' && !params.id && !params.from_event && can('analyst')) openForm(null);
  if (params.id && can('analyst')) {
    const p = projects.find((x) => String(x.id) === params.id);
    if (p) openForm(p);
  }
  if (/^\d+$/.test(params.from_event||'') && can('analyst')) {
    try {
      const event=await api('/events/'+encodeURIComponent(params.from_event));
      if(!root.isConnected||root.dataset.route!=='projects')return;
      if(event.kind!=='opportunity'||event.review_status==='rejected')throw Error('该记录不适合转换为拟投项目');
      openForm({name:event.title.slice(0,200),country:event.country,industry:event.industry,status:'prospect',note:'来源商机 #'+event.id+'\n'+(event.summary||'')});
    } catch(error) { toast(error.message,'error'); }
  }
}
