import { api, closeDrawer, fmtDate, html, mount, openDrawer, options, raw, state, toast } from '../admin.js';

const ROLE_HELP = {
  client: '客户账号：可维护个人项目和服务记录；产品按权益使用，不可访问内部项目',
  admin: '管理员：全部功能，包括账号管理',
  operator: '运营：处理客户服务、管理信源与采集、配置模型和推送，具备分析师权限',
  analyst: '分析师：查看团队资料、核验关系、维护项目和关注',
  viewer: '只读：查看团队业务资料',
};

function userForm(roles) {
  return html`<form class="form" id="userForm">
    <div class="row-2">
      <label class="field"><span>用户名（登录用）</span><input name="username" required autocomplete="off" /></label>
      <label class="field"><span>显示名</span><input name="display_name" placeholder="如 张三 · 安保部" /></label>
    </div>
    <label class="field"><span>角色</span><select name="role">${options(roles, 'analyst')}</select></label>
    <ul class="plain small muted">${Object.entries(ROLE_HELP).map(([, t]) => html`<li>${t}</li>`)}</ul>
    <label class="field"><span>初始密码（至少 8 位，请当面或通过安全渠道告知本人，并提醒登录后修改）</span>
      <input name="password" type="password" minlength="8" required autocomplete="new-password" /></label>
    <p class="form-error" id="formError" hidden></p></form>`;
}

function passwordForm(u) {
  return html`<form class="form" id="pwdForm">
    <p>为 <b>${u.display_name}</b>（${u.username}）设置新密码。保存后该账号在所有设备上的登录都会失效。</p>
    <label class="field"><span>新密码（至少 8 位）</span><input name="password" type="password" minlength="8" required autocomplete="new-password" /></label>
    <p class="form-error" id="formError" hidden></p></form>`;
}

export async function render(root) {
  const [data, logins, applications] = await Promise.all([
    api('/admin/users'), api('/admin/logins?limit=30'), api('/admin/registration-requests'),
  ]);
  mount(root, html`
    <div class="page-head"><div><h1>用户与权限</h1><p>账号与角色。停用账号或重置密码后，该账号已有的登录会立即失效。</p></div>
      <div class="right"><button class="btn primary" type="button" id="newBtn">＋ 新建账号</button></div></div>
    <section class="card flat">
      <div class="section-head"><h2>注册申请</h2><span class="muted">通过后建立客户账号，产品权益需另行开通，不授予内部项目权限</span></div>
      ${applications.length ? html`<div class="table-wrap"><table>
        <thead><tr><th>姓名</th><th>单位</th><th>用户名</th><th>申请时间</th><th>操作</th></tr></thead>
        <tbody>${applications.map((item) => html`<tr>
          <td>${item.display_name}</td><td>${item.organization}</td><td>${item.username}</td>
          <td class="small">${fmtDate(item.submitted_at, true)}</td>
          <td><div class="actions"><button class="btn sm" type="button" data-application="${item.id}" data-review="approve">通过</button>
          <button class="btn sm danger" type="button" data-application="${item.id}" data-review="reject">驳回</button></div></td>
        </tr>`)}</tbody></table></div>` : html`<p class="muted">暂无待审核申请。</p>`}
    </section>
    <div class="card flat" style="padding:0"><div class="table-wrap"><table>
      <thead><tr><th>账号</th><th>角色</th><th>状态</th><th>最近登录</th><th>创建时间</th><th></th></tr></thead>
      <tbody>${data.items.map((u) => html`<tr>
        <td><div class="title">${u.display_name}</div><div class="small muted">${u.username}${u.id === state.user.id ? '（我）' : ''}</div></td>
        <td><select data-role="${u.id}" aria-label="角色" ${u.id === state.user.id ? raw('disabled') : ''}>${options(data.roles, u.role)}</select></td>
        <td>${u.active ? html`<span class="badge brand">启用</span>` : html`<span class="badge">已停用</span>`}</td>
        <td class="small">${u.last_login_at ? fmtDate(u.last_login_at, true) : '从未登录'}</td>
        <td class="small">${fmtDate(u.created_at)}</td>
        <td style="white-space:nowrap"><button class="btn sm" type="button" data-pwd="${u.id}">重置密码</button>
          ${u.id === state.user.id ? '' : html`<button class="btn sm ghost" type="button" data-toggle="${u.id}">${u.active ? '停用' : '启用'}</button>`}</td>
      </tr>`)}</tbody></table></div></div>

    <section>
      <div class="section-head"><h2>最近登录记录</h2><span class="muted">连续失败 10 次的账号会被锁 15 分钟</span></div>
      <div class="card flat" style="padding:0"><div class="table-wrap"><table>
        <thead><tr><th>时间</th><th>用户名</th><th>结果</th><th>IP</th></tr></thead>
        <tbody>${logins.map((l) => html`<tr><td class="mono small">${fmtDate(l.at, true)}</td><td>${l.username}</td>
          <td>${l.success ? html`<span class="badge brand">成功</span>` : html`<span class="badge red">失败</span>`}</td><td class="small">${l.ip}</td></tr>`)}</tbody>
      </table></div></div>
    </section>`);

  const byId = (id) => data.items.find((u) => String(u.id) === String(id));
  root.querySelectorAll('[data-application]').forEach((button) => button.addEventListener('click', async () => {
    const { application, review } = button.dataset;
    const item = applications.find((row) => String(row.id) === application);
    const approved = review === 'approve';
    if (!confirm(approved ? `为「${item.display_name}」建立客户账号（会员需另行开通）？` : `驳回「${item.display_name}」的申请？`)) return;
    const actions = button.closest('tr').querySelectorAll('button');
    actions.forEach((action) => { action.disabled = true; });
    try {
      await api(`/admin/registration-requests/${application}/review`, { method: 'POST', body: { action: review } });
      toast(approved ? '注册申请已通过' : '注册申请已驳回');
      if (root.dataset.route === 'users') await render(root);
    } catch (err) { toast(err.message, 'error'); }
    finally { actions.forEach((action) => { action.disabled = false; }); }
  }));
  root.querySelector('#newBtn').addEventListener('click', () => {
    const el = openDrawer('新建账号', userForm(data.roles),
      { foot: html`<button class="btn" type="button" data-close>取消</button><button class="btn primary" type="submit" form="userForm">创建</button>` });
    el.querySelector('#userForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await api('/admin/users', { method: 'POST', body: Object.fromEntries(new FormData(e.target)) });
        toast('账号已创建'); closeDrawer(); render(root);
      } catch (err) { const box = el.querySelector('#formError'); box.textContent = err.message; box.hidden = false; }
    });
  });
  root.querySelectorAll('[data-role]').forEach((s) => s.addEventListener('change', async () => {
    try { await api(`/admin/users/${s.dataset.role}`, { method: 'PATCH', body: { role: s.value } }); toast('角色已更新'); }
    catch (err) { toast(err.message, 'error'); render(root); }
  }));
  root.querySelectorAll('[data-toggle]').forEach((b) => b.addEventListener('click', async () => {
    const u = byId(b.dataset.toggle);
    if (u.active && !confirm(`停用「${u.display_name}」？该账号会立即退出登录。`)) return;
    try { await api(`/admin/users/${u.id}`, { method: 'PATCH', body: { active: !u.active } }); render(root); }
    catch (err) { toast(err.message, 'error'); }
  }));
  root.querySelectorAll('[data-pwd]').forEach((b) => b.addEventListener('click', () => {
    const u = byId(b.dataset.pwd);
    const el = openDrawer('重置密码', passwordForm(u),
      { foot: html`<button class="btn" type="button" data-close>取消</button><button class="btn primary" type="submit" form="pwdForm">保存</button>` });
    el.querySelector('#pwdForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await api(`/admin/users/${u.id}/password`, { method: 'POST', body: Object.fromEntries(new FormData(e.target)) });
        toast('密码已重置'); closeDrawer();
        if (u.id === state.user.id) location.href = '/login';
      } catch (err) { const box = el.querySelector('#formError'); box.textContent = err.message; box.hidden = false; }
    });
  }));
}
