import { api, can, country, dataBadge, empty, evidenceBadge, fmtDate, html, mount, navigate, options, refreshCounts, sevBadge, state, tierBadge, toast } from '../app.js';

const QUALIFYING = new Set(['location', 'route', 'provider', 'contract']);

function evidenceRow(e = {}) {
  return html`<div class="repeat-row" data-ev>
    <select name="kind" aria-label="证据类型">${options(state.meta.evidence_kinds, e.kind || 'location')}</select>
    <input name="detail" placeholder="说明，例如：承运商确认 3 月 12 日车队经过 N39 受阻路段" value="${e.detail || ''}" />
    <input name="source_url" placeholder="来源链接（可选）" value="${e.source_url || ''}" />
    <button class="btn sm ghost" type="button" data-remove aria-label="删除这条证据">✕</button></div>`;
}

function collect(form) {
  const evidence = [...form.querySelectorAll('[data-ev]')].map((row) => ({
    kind: row.querySelector('[name=kind]').value,
    detail: row.querySelector('[name=detail]').value.trim(),
    source_url: row.querySelector('[name=source_url]').value.trim(),
  })).filter((e) => e.detail);
  const detail = form.querySelector('[name=disruption]').value.trim();
  return {
    relation_evidence: evidence,
    disruption_evidence: detail ? { detail, source_url: form.querySelector('[name=disruption_url]').value.trim() } : null,
    note: form.querySelector('[name=note]').value.trim(),
  };
}

function gate(body) {
  const hasRelation = body.relation_evidence.some((e) => QUALIFYING.has(e.kind));
  const hasProximityOnly = !hasRelation && body.relation_evidence.some((e) => e.kind === 'proximity');
  const hasDisruption = !!body.disruption_evidence;
  return { ok: hasRelation && hasDisruption, hasRelation, hasDisruption, hasProximityOnly };
}

function detail(rel) {
  const ev = rel.event;
  return html`
    <div class="card">
      <div class="badges">${tierBadge(rel.tier)}${sevBadge(ev.severity, ev.kind)}${evidenceBadge(ev.evidence_level)}${dataBadge(ev.data_status)}
        <span class="muted small">${country(ev.country)} · ${fmtDate(ev.event_date)} · ${ev.source_count} 个信源</span></div>
      <h2 style="margin:8px 0 4px">${(rel.questions || [])[0] || '核实事件与项目的关系'}</h2>
      <p class="muted">项目 ${rel.project.code} ${rel.project.name} ← <a href="#/events?id=${ev.id}">${ev.title}</a></p>
      ${ev.summary ? html`<p style="margin-top:8px">${ev.summary}</p>` : ''}
    </div>

    <div class="evidence-cols">
      <div><h4>已有依据（自动匹配）</h4><ul class="plain small">${(rel.basis || []).map((b) => html`<li>${b.detail}</li>`)}</ul></div>
      <div><h4>还缺的证据</h4><ul class="plain small">${(rel.missing || []).length ? rel.missing.map((m) => html`<li>${m}</li>`) : html`<li>关系证据与业务受扰证据</li>`}</ul></div>
    </div>

    <form class="card form" id="verifyForm">
      <div class="field"><span>关系证据（至少一项具体地点 / 路线 / 服务商 / 合同关系）</span>
        <div class="repeat" id="evRows">${(rel.relation_evidence || []).length ? rel.relation_evidence.map(evidenceRow) : evidenceRow()}</div>
        <div><button class="btn sm" type="button" id="addEv">＋ 添加一条证据</button></div>
        <span class="hint">「空间相近」只能提出问题，不计入升级条件。</span></div>
      <div class="row-2">
        <label class="field"><span>业务受扰证据</span><textarea name="disruption" placeholder="例如：项目 3 月 12–14 日两批铜精矿因路段封闭滞留，承运商书面确认">${rel.disruption_evidence?.detail || ''}</textarea></label>
        <label class="field"><span>受扰证据来源链接（可选）</span><input name="disruption_url" value="${rel.disruption_evidence?.source_url || ''}" /></label>
      </div>
      <div class="row-2">
        <div class="field"><span>核验人</span><p style="padding:8px 0">${state.user.display_name || state.user.username}（当前账号）</p></div>
        <label class="field"><span>备注 / 降级或驳回原因</span><input name="note" value="${rel.note || ''}" /></label>
      </div>
      <div class="gate" id="gate"></div>
      <div class="actions" style="display:flex;gap:8px;flex-wrap:wrap">
        <button class="btn primary" type="submit" id="upgradeBtn">升级为已核实直接影响</button>
        ${rel.tier !== 'indirect' ? html`<button class="btn" type="button" id="downgradeBtn">降为间接关联</button>` : ''}
        <button class="btn danger" type="button" id="rejectBtn">驳回（无关）</button>
      </div>
    </form>`;
}

export async function render(root, params) {
  const rels = await api('/relations?tier=pending,indirect&freshness=current');
  rels.sort((a, b) => (a.tier === b.tier ? 0 : a.tier === 'pending' ? -1 : 1));
  const selected = rels.find((r) => String(r.id) === params.id) || rels[0];
  mount(root, html`
    <div class="page-head"><div><h1>关系核验工作台</h1><p>逐项补齐事件与项目的关系证据；不以空间相近替代业务关系</p></div></div>
    <div class="rule-note"><b>核验铁律：</b>「空间相近」只提出核实问题。只有补齐具体地点、路线、服务商、合同关系之一，并确认业务确实受扰，才能升级为项目告警。</div>
    ${rels.length ? html`
      <div class="workbench">
        <div class="wb-list" role="list">${rels.map((r) => html`
          <button type="button" role="listitem" data-id="${r.id}" class="${r.id === selected.id ? 'active' : ''}">
            <span class="badges">${tierBadge(r.tier)}<span class="small muted">${r.project.code}</span></span>
            <span>${(r.questions || [])[0] || r.event.title}</span>
            <span class="small muted">${r.event.title}</span></button>`)}</div>
        <div id="wbDetail" style="display:grid;gap:16px">${detail(selected)}</div>
      </div>`
    : html`<div class="card">${empty('没有待核实的关系', '当前事件没有命中项目依赖，或都已处理完毕。', { href: '#/monitor', label: '回到项目监控' })}</div>`}`);
  if (!rels.length) return;

  root.querySelectorAll('.wb-list button').forEach((b) => b.addEventListener('click', () => navigate('verify', { id: b.dataset.id })));
  const form = root.querySelector('#verifyForm');
  if (!can('analyst')) {
    form.querySelectorAll('input, textarea, select, button').forEach((x) => { x.disabled = true; });
    form.insertAdjacentHTML('afterbegin', '<div class="info-note">当前账号为只读，可以查看证据，不能升级、降级或驳回。</div>');
    return;
  }
  const rows = form.querySelector('#evRows');
  const updateGate = () => {
    const g = gate(collect(form));
    form.querySelector('#upgradeBtn').disabled = !g.ok;
    root.querySelector('#gate').innerHTML = html`
      <div class="${g.hasRelation ? 'ok' : 'no'}">${g.hasRelation ? '✓' : '✗'} 项目关系证据至少 1 项明确${g.hasProximityOnly ? '（仅有空间相近，不计入）' : ''}</div>
      <div class="${g.hasDisruption ? 'ok' : 'no'}">${g.hasDisruption ? '✓' : '✗'} 业务受扰证据必须确认</div>`.s;
  };
  form.addEventListener('input', updateGate);
  form.addEventListener('change', updateGate);
  form.querySelector('#addEv').addEventListener('click', () => { rows.insertAdjacentHTML('beforeend', evidenceRow().s); updateGate(); });
  rows.addEventListener('click', (e) => {
    if (!e.target.closest('[data-remove]')) return;
    e.target.closest('[data-ev]').remove();
    if (!rows.children.length) rows.insertAdjacentHTML('beforeend', evidenceRow().s);
    updateGate();
  });
  updateGate();

  const act = async (path, body, msg) => {
    try {
      await api(`/relations/${selected.id}/${path}`, { method: 'POST', body });
      toast(msg);
      refreshCounts();
      render(root, {});
    } catch (err) {
      toast(err.detail?.missing ? `${err.message}：${err.detail.missing.join('；')}` : err.message, 'error');
    }
  };
  form.addEventListener('submit', (e) => { e.preventDefault(); act('verify', collect(form), '已升级为已核实直接影响，强提醒已生成'); });
  form.querySelector('#downgradeBtn')?.addEventListener('click', () => {
    const b = collect(form);
    act('downgrade', { reason: b.note }, '已降为间接关联');
  });
  form.querySelector('#rejectBtn').addEventListener('click', () => {
    const b = collect(form);
    if (!b.note) { toast('请先在「备注」里写明驳回原因', 'error'); form.querySelector('[name=note]').focus(); return; }
    act('reject', { reason: b.note }, '已驳回');
  });
}
