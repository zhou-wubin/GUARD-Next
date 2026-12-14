import { api, fmtDate, html, mount, toast } from '../admin.js';
import { renderSettings } from './settings-form.js';

async function usageTable(el) {
  const rows = await api('/admin/usage?days=14');
  mount(el, rows.length ? html`<div class="card flat" style="padding:0"><div class="table-wrap"><table>
      <thead><tr><th>日期</th><th>模型</th><th>调用</th><th>失败</th><th>输入 token</th><th>缓存命中</th><th>输出 token</th><th>估算费用</th></tr></thead>
      <tbody>${rows.map((r) => html`<tr><td class="mono small">${fmtDate(r.day)}</td><td>${r.model}</td><td class="num">${r.calls}</td>
        <td class="num">${r.failures}</td><td class="num">${r.tokens.input}</td><td class="num">${r.tokens.cache_read}</td>
        <td class="num">${r.tokens.output}</td><td class="num">${r.cost_usd == null ? '—' : `$${r.cost_usd}`}</td></tr>`)}</tbody></table></div></div>
      <p class="small muted" style="margin-top:6px">未登记价格的模型显示「—」，不代表免费；实际费用以服务商账单为准。</p>`
    : html`<div class="card flat"><p class="muted">近 14 天没有大模型调用。</p></div>`);
}

export async function render(root) {
  mount(root, html`
    <div class="page-head"><div><h1>大模型配置</h1><p>开关、供应商、模型和 API Key。保存后下一篇文章就按新配置打标，不用重启服务。</p></div>
      <div class="right"><button class="btn" type="button" id="testBtn">测试连接</button></div></div>
    <div class="info-note">API Key 只显示末四位；留空表示不修改。开启后会将符合条件的新闻标题和正文或摘要发送至所选模型服务商，用于生成标签和中文摘要，并可能产生 API 费用。失败或超过每日调用上限时自动回退到规则打标。</div>
    <div id="testResult"></div>
    <div id="form"></div>
    <section><div class="section-head"><h2>近 14 天用量</h2></div><div id="usage"></div></section>`);
  await Promise.all([renderSettings(root.querySelector('#form'), 'llm'), usageTable(root.querySelector('#usage'))]);

  root.querySelector('#testBtn').addEventListener('click', async (e) => {
    e.target.disabled = true;
    e.target.textContent = '测试中…';
    const box = root.querySelector('#testResult');
    try {
      const r = await api('/admin/settings/llm/test', { method: 'POST' });
      box.innerHTML = (r.ok
        ? html`<div class="info-note">✓ 连接正常：${r.model}，用时 ${r.seconds} 秒。示例新闻被标注为「${r.title_zh}」。</div>`
        : html`<div class="rule-note"><b>连接失败：</b>${r.error}</div>`).s;
      usageTable(root.querySelector('#usage'));
    } catch (err) { toast(err.message, 'error'); }
    e.target.disabled = false;
    e.target.textContent = '测试连接';
  });
}
