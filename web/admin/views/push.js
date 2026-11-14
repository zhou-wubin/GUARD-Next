import { api, html, mount, toast } from '../admin.js';
import { renderSettings } from './settings-form.js';

export async function render(root) {
  mount(root, html`
    <div class="page-head"><div><h1>推送渠道</h1><p>把提醒推到企业微信、钉钉或飞书群机器人。默认只推「强提醒」（已核实直接影响），其余级别只进消息中心。</p></div>
      <div class="right"><button class="btn" type="button" id="testBtn">发送测试消息</button></div></div>
    <div class="info-note">在群里添加「自定义机器人」后复制它的 Webhook 地址填到下面。地址相当于密码，只显示末四位。</div>
    <div id="testResult"></div>
    <div id="form"></div>`);
  await renderSettings(root.querySelector('#form'), 'push');

  root.querySelector('#testBtn').addEventListener('click', async (e) => {
    e.target.disabled = true;
    const box = root.querySelector('#testResult');
    try {
      const r = await api('/admin/settings/push/test', { method: 'POST' });
      box.innerHTML = (r.ok ? html`<div class="info-note">✓ 已发送，请到群里确认是否收到测试消息。</div>`
        : html`<div class="rule-note"><b>发送失败：</b>${r.error}</div>`).s;
    } catch (err) { toast(err.message, 'error'); }
    e.target.disabled = false;
  });
}
