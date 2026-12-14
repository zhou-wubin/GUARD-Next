// 后台配置表单：按服务端给的字段说明渲染，保存后立即生效。密钥字段只显示末四位，留空表示不修改。
import { api, fmtDate, html, mount, raw, toast } from '../admin.js';

export const CHOICE_LABELS = {
  qwen: '阿里云百炼 · 千问', deepseek: 'DeepSeek', claude: 'Claude',
  wecom: '企业微信', dingtalk: '钉钉', feishu: '飞书', json: '通用 JSON',
  strong: '强提醒', watch: '关注', opportunity: '机会匹配', weak: '弱提醒',
};

function field(item) {
  const label = (v) => item.choice_labels?.[v] || CHOICE_LABELS[v] || v;
  const fromAdmin = item.source === '后台';
  const defaultText = item.default === null || item.default === undefined ? ''
    : Array.isArray(item.default) ? item.default.map(label).join('、') || '（不选）'
      : typeof item.default === 'boolean' ? (item.default ? '开启' : '关闭') : String(item.default || '（空）');
  const source = html`<span class="muted small">来源：${item.source}${item.updated_by ? `（${item.updated_by} 于 ${fmtDate(item.updated_at, true)} 修改）` : ''}
    ${fromAdmin && !item.secret ? html` · 默认值 ${defaultText} <button class="btn sm ghost" type="button" data-reset="${item.key}">恢复默认</button>` : ''}</span>`;
  let control;
  if (item.type === 'bool') {
    control = html`<select name="${item.key}"><option value="true" ${item.value ? raw('selected') : ''}>开启</option><option value="false" ${item.value ? '' : raw('selected')}>关闭</option></select>`;
  } else if (item.type === 'list') {
    control = html`<div class="check-grid">${item.choices.map((c) => html`<label><input type="checkbox" name="${item.key}" value="${c}" ${item.value.includes(c) ? raw('checked') : ''} />${label(c)}</label>`)}</div>`;
  } else if (item.choices.length) {
    control = html`<select name="${item.key}">${item.choices.map((c) => html`<option value="${c}" ${c === item.value ? raw('selected') : ''}>${label(c)}</option>`)}</select>`;
  } else if (item.secret) {
    control = html`<input name="${item.key}" type="password" autocomplete="off" placeholder="${item.configured ? item.value + '，留空表示不修改' : '未配置'}" />
      ${item.configured && item.source === '后台' ? html`<label class="small" style="display:flex;gap:6px;align-items:center"><input type="checkbox" name="${item.key}__clear" />清除后台保存的值（回落到 .env）</label>` : ''}`;
  } else if (item.type === 'int' || item.type === 'float') {
    control = html`<input name="${item.key}" type="number" step="${item.type === 'float' ? '0.01' : '1'}"
      min="${item.min ?? 0}" ${item.max != null ? raw(`max="${item.max}"`) : ''} value="${item.value}" />
      ${item.max != null ? html`<span class="hint">取值范围 ${item.min ?? 0} – ${item.max}</span>` : ''}`;
  } else {
    control = html`<input name="${item.key}" value="${item.value}" />`;
  }
  return html`<div class="field"><span>${item.label}</span>${control}${item.help ? html`<span class="hint">${item.help}</span>` : ''}${source}</div>`;
}

function collect(form, items) {
  const changes = {};
  for (const item of items) {
    if (item.type === 'bool') changes[item.key] = form.querySelector(`[name=${item.key}]`).value === 'true';
    else if (item.type === 'list') changes[item.key] = [...form.querySelectorAll(`[name=${item.key}]:checked`)].map((x) => x.value);
    else if (item.secret) {
      const typed = form.querySelector(`[name=${item.key}]`).value.trim();
      const clear = form.querySelector(`[name=${item.key}__clear]`)?.checked;
      changes[item.key] = typed || (clear ? '' : null);
    } else if (item.type === 'int' || item.type === 'float') changes[item.key] = Number(form.querySelector(`[name=${item.key}]`).value || 0);
    else changes[item.key] = form.querySelector(`[name=${item.key}]`).value.trim();
  }
  return changes;
}

export async function renderSettings(el, group, { onSaved } = {}) {
  const data = await api(`/admin/settings/${group}`);
  mount(el, html`<form class="card form" id="settingsForm">
      ${data.items.map(field)}
      <div><button class="btn primary" type="submit">保存</button></div>
    </form>`);
  el.querySelectorAll('[data-reset]').forEach((b) => b.addEventListener('click', async () => {
    try {
      await api(`/admin/settings/${group}/reset`, { method: 'POST', body: { keys: [b.dataset.reset] } });
      toast('已恢复默认值');
      await renderSettings(el, group, { onSaved });
    } catch (err) { toast(err.message, 'error'); }
  }));
  el.querySelector('#settingsForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await api(`/admin/settings/${group}`, { method: 'PUT', body: collect(e.target, data.items) });
      toast('已保存，立即生效');
      await renderSettings(el, group, { onSaved });
      onSaved?.();
    } catch (err) { toast(err.message, 'error'); }
  });
}
