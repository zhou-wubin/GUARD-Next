import { api, closeDrawer, country, fmtDate, html, mount, openDrawer, options, raw, safeUrl, state, toast } from '../admin.js';

function sourceForm(s = {}) {
  const m = state.meta;
  return html`<form class="form" id="sourceForm">
    <div class="row-2">
      <label class="field"><span>名称</span><input name="name" required value="${s.name || ''}" /></label>
      <label class="field"><span>类型</span><select name="kind">${options(m.source_kinds, s.kind || 'rss')}</select></label>
    </div>
    <label class="field"><span>地址</span><input name="url" value="${s.url || ''}" placeholder="RSS / 列表页地址；GDELT、世界银行、NewsData.io 可留空" /></label>
    <label class="field"><span>检索式 / 附加参数</span><input name="query" value="${s.query || ''}" placeholder='(Chinese OR China) mine Zambia' />
      <span class="hint">GDELT 填检索式。世界银行和 NewsData.io 填查询参数，如 country=ke,ng&amp;category=business。密钥从服务环境读取。</span></label>
    <div class="row-3">
      <label class="field"><span>语言</span><select name="language">${options({ en: '英文', fr: '法文', zh: '中文', pt: '葡萄牙文', ar: '阿拉伯文', multi: '多语' }, s.language || 'en')}</select></label>
      <label class="field"><span>可信度</span><select name="credibility">${options(m.credibility, s.credibility || 'mainstream')}</select></label>
      <label class="field"><span>默认国家</span><select name="country_hint">${options(m.countries, s.country_hint || '', { blank: '无（泛非媒体）' })}</select></label>
    </div>
    <div class="row-2">
      <label class="field"><span>列表页链接选择器</span><input name="list_selector" value="${s.list_selector || ''}" placeholder="如 article h2 a" /><span class="hint">仅列表页类型使用。</span></label>
      <label class="field"><span>链接需匹配的正则</span><input name="link_pattern" value="${s.link_pattern || ''}" placeholder="如 /news/\\d+" /></label>
    </div>
    <div class="row-3">
      <label class="field"><span>采集间隔（分钟）</span><input type="number" min="5" name="interval_min" value="${s.interval_min || 60}" /></label>
      <label class="field"><span>抓取原文</span><select name="fetch_full_text">${options({ true: '是', false: '否（只用摘要）' }, String(s.fetch_full_text ?? true))}</select></label>
      <label class="field"><span>启用</span><select name="enabled">${options({ true: '启用', false: '停用' }, String(s.enabled ?? true))}</select></label>
    </div>
    <label class="field"><span>公开首页展示</span><select name="public_listing">${options({ true: '公开新闻标题与来源', false: '仅登录后可见' }, String(s.public_listing ?? false))}</select>
      <span class="hint">仅对可公开传播的 RSS 或世界银行信源开启。首页展示相关资讯的标题、时间及原文链接，不展示全文、项目或内部研判。</span></label>
    <div class="info-note">爬虫会遵守 robots.txt，并对同一域名至少间隔 2 秒请求；不绕过登录或验证码。</div>
    <p class="form-error" id="formError" hidden></p>
  </form>`;
}

function openForm(s, root) {
  const el = openDrawer(s ? `编辑信源：${s.name}` : '新增信源', sourceForm(s), {
    foot: html`${s ? html`<button class="btn danger" type="button" id="deleteBtn">删除</button>` : ''}
      <button class="btn" type="button" data-close>取消</button><button class="btn primary" type="submit" form="sourceForm">保存</button>`,
  });
  const form = el.querySelector('#sourceForm');
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(form));
    body.interval_min = Number(body.interval_min);
    body.fetch_full_text = body.fetch_full_text === 'true';
    body.enabled = body.enabled === 'true';
    body.public_listing = body.public_listing === 'true';
    try {
      await api(s ? `/admin/sources/${s.id}` : '/admin/sources', { method: s ? 'PUT' : 'POST', body });
      toast('已保存'); closeDrawer(); render(root);
    } catch (err) { const box = form.querySelector('#formError'); box.textContent = err.message; box.hidden = false; }
  });
  el.querySelector('#deleteBtn')?.addEventListener('click', async () => {
    if (!confirm(`删除信源「${s.name}」？已采集的文章会保留。`)) return;
    await api(`/admin/sources/${s.id}`, { method: 'DELETE' });
    toast('已删除'); closeDrawer(); render(root);
  });
}

// 世界银行采购这类结构化信源：预览里直接看到阶段、截止日期、授标金额
function opportunity(i) {
  if (!i.opp_stage) return '';
  const parts = [state.meta.opportunity_stages[i.opp_stage] || i.opp_stage];
  if (i.opp_deadline) parts.push(`截止 ${i.opp_deadline}`);
  if (i.opp_amount) parts.push(i.opp_amount);
  if (i.china_related) parts.push('涉中资');
  return ' · ' + parts.join(' · ');
}

async function testSource(s) {
  openDrawer(`测试采集：${s.name}`, html`<div class="loading">正在抓取列表…</div>`);
  const res = await api(`/admin/sources/${s.id}/test`, { method: 'POST' });
  const body = res.ok ? html`
    <div class="info-note">抓到 ${res.count} 条，下表预览前 ${res.items.length} 条的规则打标结果（只看标题和摘要，不入库）。</div>
    <div class="article-list">${res.items.map((i) => html`<a href="${safeUrl(i.url)}" target="_blank" rel="noopener noreferrer">
      <div>${i.title}</div><div class="small muted">${i.relevant ? raw('<b style="color:var(--brand)">相关</b>') : '不相关'} · ${i.countries.map(country).join('、') || '未识别国家'}
      ${i.risk_tags.length ? ' · ' + i.risk_tags.map((t) => state.meta.risk_tags[t]).join('、') : ''}${opportunity(i)}</div></a>`)}</div>`
    : html`<div class="rule-note"><b>采集失败：</b>${res.error}</div>`;
  openDrawer(`测试采集：${s.name}`, body);
}

export async function render(root) {
  const sources = await api('/admin/sources');
  const m = state.meta;
  mount(root, html`
    <div class="page-head"><div><h1>信源管理</h1><p>${sources.filter((s) => s.enabled).length} 个启用信源；worker 进程按各自间隔自动采集。</p></div>
      <div class="right"><button class="btn primary" type="button" id="newBtn">＋ 新增信源</button></div></div>
    <div class="card flat" style="padding:0"><div class="table-wrap"><table>
      <thead><tr><th>信源</th><th>类型</th><th>语言 / 国家</th><th>可信度</th><th>间隔</th><th>上次采集</th><th></th></tr></thead>
      <tbody>${sources.map((s) => html`<tr>
        <td><div class="title">${s.name}${s.public_listing ? ' · 公开展示' : ''}</div><div class="small muted" style="word-break:break-all">${[s.url, s.query].filter(Boolean).join(' · ')}</div></td>
        <td>${m.source_kinds[s.kind]}</td>
        <td>${s.language === 'multi' ? '多语' : s.language}${s.country_hint ? ' · ' + country(s.country_hint) : ''}</td>
        <td>${m.credibility[s.credibility]}</td>
        <td class="num">${s.interval_min}′</td>
        <td><span class="status-dot ${s.enabled ? s.last_status : ''}"></span>${s.enabled ? (s.last_fetched_at ? fmtDate(s.last_fetched_at, true) : '未采集') : '已停用'}
          ${s.last_status === 'ok' ? html`<div class="small muted">${s.last_count} 条</div>` : ''}
          ${s.last_status === 'error' ? html`<div class="small" style="color:var(--red)">${s.last_error.slice(0, 120)}</div>` : ''}</td>
        <td style="white-space:nowrap"><button class="btn sm" type="button" data-test="${s.id}">测试</button>
          <a class="btn sm ghost" href="#/articles?source_id=${s.id}">文章</a>
          <button class="btn sm ghost" type="button" data-edit="${s.id}">编辑</button></td></tr>`)}</tbody></table></div></div>`);
  root.querySelector('#newBtn').addEventListener('click', () => openForm(null, root));
  root.querySelectorAll('[data-edit]').forEach((b) => b.addEventListener('click', () => openForm(sources.find((s) => String(s.id) === b.dataset.edit), root)));
  root.querySelectorAll('[data-test]').forEach((b) => b.addEventListener('click', () => testSource(sources.find((s) => String(s.id) === b.dataset.test)).catch((err) => toast(err.message, 'error'))));
}
