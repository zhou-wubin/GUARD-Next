import { api, empty, fmtDate, html, mount, options, toast } from '../admin.js';

const STATUS = { active: '有效', revoked: '已撤销', expired: '已到期' };

export async function render(root, params = {}, created = null) {
  const [keys, allProjects] = await Promise.all([api('/v1/integration/keys'), api('/projects')]);
  const projects = allProjects.filter((p) => p.data_status === 'live');
  mount(root, html`<div class="page-head"><div><h1>应用接入</h1>
    <p>给企业系统发一张项目查询凭证。接入方只能按研判编号读取该项目的已发布结果与撤回状态。</p></div></div>
    ${created ? html`<section class="card flat"><h2>保存新凭证</h2><p>只显示这一次，请交给接入方保管。</p>
      <label class="field"><span>应用凭证</span><input class="mono" id="newToken" type="text" readonly autocomplete="off" value="${created.token}" /></label>
      <p class="small muted">有效期至 ${fmtDate(created.expires_at, true)}。请求头使用 <code>Authorization: Bearer 应用凭证</code>。</p>
      <div><button class="btn" type="button" id="hideToken">关闭凭证显示</button></div></section>` : ''}
    ${projects.length ? html`<form class="card form" id="keyForm"><h2>创建查询凭证</h2>
      <label class="field"><span>项目</span><select name="project_id" required>${options(Object.fromEntries(projects.map((p) => [p.id, p.code + ' · ' + p.name])), '', { blank: '选择项目' })}</select></label>
      <div class="assessment-columns">
        <label class="field"><span>用途</span><input name="label" required maxlength="100" placeholder="如：CRM 查询" /></label>
        <label class="field"><span>有效天数</span><input type="number" name="expires_days" required min="1" max="180" value="30" /></label>
      </div>
      <p class="form-error" id="keyError" role="alert" hidden></p>
      <div><button class="btn primary" type="submit">创建凭证</button></div></form>`
      : html`<section class="card flat">${empty('暂无可接入项目', '演示项目不会开放应用调用。登记真实项目后可创建凭证。', { href: '/team#/projects', label: '查看项目台账' })}</section>`}
    <section class="card flat"><h2>查询凭证</h2>
      ${keys.length ? html`<div class="table-wrap"><table>
        <thead><tr><th>用途</th><th>项目</th><th>到期时间</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>${keys.map((k) => html`<tr><td>${k.label}</td><td>${k.project_code}</td><td>${fmtDate(k.expires_at, true)}</td><td>${STATUS[k.status]}</td>
          <td>${k.status === 'active' ? html`<button type="button" class="btn sm danger" data-revoke="${k.key_id}">撤销</button>` : ''}</td></tr>`)}</tbody>
      </table></div>` : html`<p class="muted">尚未创建凭证。</p>`}
      <p class="small muted"><code>GET /api/v1/decisions/{decision_id}</code> · 研判编号在研判详情页底部。</p>
    </section>`);
  root.querySelector('#hideToken')?.addEventListener('click', () => render(root));
  root.querySelector('#keyForm')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const fields = new FormData(event.target);
    const button = event.submitter;
    const error = root.querySelector('#keyError');
    button.disabled = true;
    error.hidden = true;
    try {
      const key = await api('/v1/integration/keys', { method: 'POST', body: {
        project_id: Number(fields.get('project_id')), label: fields.get('label'), expires_days: Number(fields.get('expires_days')),
      } });
      await render(root, params, key);
      root.querySelector('#newToken')?.select();
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
    } finally { button.disabled = false; }
  });
  root.querySelectorAll('[data-revoke]').forEach((button) => button.addEventListener('click', async () => {
    if (!confirm('撤销后，使用这张凭证的系统将无法继续查询。确定撤销？')) return;
    try { await api('/v1/integration/keys/' + button.dataset.revoke, { method: 'DELETE' }); toast('凭证已撤销'); await render(root); }
    catch (err) { toast(err.message, 'error'); }
  }));
}
