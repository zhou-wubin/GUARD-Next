import { api, badge, closeDrawer, country, html, mount, openDrawer, options, raw, state, toast } from '../admin.js';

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

export async function render(root) {
  const rows = await api('/admin/knowledge');
  mount(root, html`<header class="page-head"><div><h1>专业知识库</h1>
    <p>收录法规、政策和官方指引。按条款录入，有助于核对出处和适用日期。</p></div>
    <div class="right"><a href="/#/ask" class="btn">打开专业问答</a><button class="btn primary" id="addKnowledge">录入资料</button></div></header>
    <section class="card flat" style="padding:0">${rows.length ? html`<div class="table-wrap"><table>
      <thead><tr><th>资料</th><th>国家</th><th>主题</th><th>生效日期</th><th>状态</th><th>操作</th></tr></thead>
      <tbody>${rows.map((row) => html`<tr><td><b>${row.title}</b><div class="small muted">${row.authority} · ${row.reference}</div></td>
        <td>${country(row.country)}</td><td>${TOPICS[row.topic]}</td><td>${row.effective_from || '未登记'}</td>
        <td>${row.active ? badge('已纳入', 'brand') : badge('未启用')}</td><td><button class="btn sm" data-edit="${row.id}">编辑</button></td></tr>`)}</tbody>
      </table></div>` : html`<p style="padding:16px">尚未录入专业资料。</p>`}</section>`);
  root.querySelector('#addKnowledge').addEventListener('click', () => edit(root));
  root.querySelectorAll('[data-edit]').forEach((button) => button.addEventListener('click', async () => {
    try { edit(root, await api('/admin/knowledge/' + button.dataset.edit)); }
    catch (error) { toast(error.message, 'error'); }
  }));
}
