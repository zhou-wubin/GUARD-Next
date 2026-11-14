import { api, badge, can, dataBadge, empty, fmtDate, html, mount, options, parseHash, render as refreshPage, safeUrl, toast } from '../app.js';
import { pageLinks, pageNumber } from '../lists.js';

const MATCH = { pending: '待核验', indirect: '间接关联', weak: '仅国别相关', unmatched: '按现有资料未命中' };
const STATUS = { draft: '待核验', needs_review: '需重新评估', published: '已发布', withdrawn: '已撤回' };
const ACTIONS = { assessed: '发起研判', reassessed: '重新评估', reviewed: '记录核验', published: '发布', withdrawn: '撤回' };
const KIND = { route: '运输路线', location: '作业地点', provider: '服务商', contract: '合同关系' };

export function decisionBadge(d) {
  const label = d.status === 'draft' && d.review ? '已核验 · 待发布' : STATUS[d.status];
  return badge(label, d.status === 'published' ? 'brand' : d.status === 'withdrawn' ? '' : 'amber');
}

export function decisionList(records, { showEmpty = true } = {}) {
  return records.length ? html`<div class="decision-list">${records.map((d) => html`<article class="decision-row">
    <div class="decision-row-main">
      <div class="decision-row-label">${d.project.code} · ${d.project.name}</div>
      <h3><a href="#/decisions?id=${d.decision_id}">${d.event.title}</a></h3>
      <span class="decision-row-meta">${d.review
        ? (d.review.outcome === 'confirmed' ? '人工确认直接影响' : '人工排除直接影响') : '机器评估：' + MATCH[d.match.tier]} · v${d.revision} · ${fmtDate(d.updated_at, true)}</span>
    </div>
    <div class="decision-row-status">${decisionBadge(d)} ${d.sample ? dataBadge('prototype_demo') : ''}</div>
  </article>`)}</div>` : showEmpty ? empty('暂无研判记录', '可以从风险事件或项目详情开始。') : '';
}

function assessmentSummary(d) {
  const gaps = [...d.match.missing, ...d.gaps];
  return html`<section class="card flat decision-panel">
    <div class="work-panel-head"><h2>${d.review ? '初始机器评估' : '机器评估'}</h2>${badge(MATCH[d.match.tier], d.review ? '' : d.match.tier === 'pending' ? 'amber' : 'blue')}</div>
    ${d.match.basis.length ? html`<div class="assessment-basis"><h3>命中依据</h3><ul class="plain">${d.match.basis.map((b) => html`<li>${b.detail}</li>`)}</ul></div>` : ''}
    <div class="assessment-columns assessment-findings">
      <section><h3>${d.review ? '评估时的核实问题' : '下一步核实'}</h3><ul class="plain">${d.match.questions.map((q) => html`<li>${q}</li>`)}</ul></section>
      <section><h3>${d.review ? '评估时的证据缺口' : '证据缺口'}</h3>${gaps.length
        ? html`<ul class="plain">${gaps.map((m) => html`<li>${m}</li>`)}</ul>`
        : html`<p class="muted">暂无具体缺项。</p>`}</section>
    </div>
  </section>`;
}

function decisionSources(d) {
  return html`<section class="card flat decision-panel">
    <div class="work-panel-head"><h2>事件出处</h2><span class="small muted">${d.sources.length} 条</span></div>
    ${d.sources.length ? html`<ul class="decision-sources">${d.sources.map((s) => html`<li>
      <a href="${safeUrl(s.url)}" target="_blank" rel="noopener noreferrer"><span>${s.title || s.domain}
        ${s.domain ? html`<small>${s.domain}</small>` : ''}</span><span aria-hidden="true">↗</span></a></li>`)}</ul>`
      : html`<p class="muted">本事件未附报道链接。</p>`}
  </section>`;
}

function evidenceReference(reference) {
  const link = safeUrl(reference);
  return link === '#' ? html`<span class="evidence-ref">${reference}</span>`
    : html`<a class="evidence-ref" href="${link}" target="_blank" rel="noopener noreferrer">查看证据原文 <span aria-hidden="true">↗</span></a>`;
}

function humanReview(d) {
  const review = d.review;
  const confirmed = review.outcome === 'confirmed';
  return html`<section class="card flat decision-panel decision-outcome">
    <div class="work-panel-head"><h2>人工核验</h2><span class="small muted">${review.by} · ${fmtDate(review.at, true)}</span></div>
    <div class="decision-outcome-copy"><strong>${confirmed ? '确认直接影响' : '排除直接影响'}</strong><p>${review.note}</p></div>
    ${review.relationship.length || review.disruption ? html`<div class="assessment-columns decision-proof">
      ${review.relationship.length ? html`<section><h3>关系证据</h3>
        ${review.relationship.map((e) => html`<div class="proof-item"><span class="small muted">${KIND[e.kind] || '关系证据'}</span><p>${e.detail}</p>${evidenceReference(e.reference)}</div>`)}
      </section>` : ''}
      ${review.disruption ? html`<section><h3>业务受扰证据</h3><div class="proof-item">
        <p>${review.disruption.detail}</p>${evidenceReference(review.disruption.reference)}</div></section>` : ''}
    </div>` : ''}
  </section>`;
}

function decisionHistory(history) {
  return html`<section class="card flat decision-panel">
    <div class="work-panel-head"><h2>版本记录</h2><span class="small muted">最近 ${history.length} 次</span></div>
    <ol class="decision-history">${history.map((r) => html`<li>
      <strong>${ACTIONS[r.action]} <span>v${r.revision}</span></strong>
      <small>${r.actor} · ${fmtDate(r.updated_at, true)}</small>
      ${r.withdrawal_reason ? html`<p>${r.withdrawal_reason}</p>` : ''}
    </li>`)}</ol>
  </section>`;
}

function reviewForm(d) {
  const canConfirm = !d.historical && !d.prospect;
  const review = d.review;
  const first = review?.relationship?.[0];
  return html`<form class="card form decision-panel" id="reviewForm">
    <h2>${review ? '修改核验' : '补证与核验'}</h2>
    <label class="field"><span>核验结论</span><select name="outcome" required>${options(canConfirm
      ? { confirmed: '确认直接影响', rejected: '排除直接影响' } : { rejected: '排除直接影响' },
      review?.outcome || '', { blank: '请选择' })}</select></label>
    <div class="assessment-columns" id="reviewEvidence" hidden>
      <fieldset class="evidence-field"><legend>关系证据</legend>
        <label class="field"><span>类型</span><select name="kind">${options(KIND, first?.kind || 'route')}</select></label>
        <label class="field"><span>说明</span><textarea name="relationship_detail" maxlength="2500">${first?.detail || ''}</textarea></label>
        <label class="field"><span>链接或记录编号</span><input name="relationship_ref" maxlength="2500" value="${first?.reference || ''}" /></label>
      </fieldset>
      <fieldset class="evidence-field"><legend>业务受扰证据</legend>
        <label class="field"><span>说明</span><textarea name="disruption_detail" maxlength="2500">${review?.disruption?.detail || ''}</textarea></label>
        <label class="field"><span>链接或记录编号</span><input name="disruption_ref" maxlength="2500" value="${review?.disruption?.reference || ''}" /></label>
      </fieldset>
    </div>
    <label class="field"><span>核验说明</span><textarea name="note" required maxlength="2500">${review?.note || ''}</textarea></label>
    <div><button type="submit" class="btn primary">保存核验</button></div>
  </form>`;
}

async function detail(root, id) {
  const staff = can('analyst');
  const d = await api('/v1/decisions/' + encodeURIComponent(id));
  const history = staff ? await api('/v1/decisions/' + encodeURIComponent(id) + '/history') : [];
  const review = d.review;
  const projectLink = '#/project-home?id=' + d.project.id;
  const eventLink = '#/events?id=' + d.event.id;
  const retry = '#/assess?project_id=' + d.project.id + '&event_id=' + d.event.id;
  const draft = d.publication === 'draft' && d.status !== 'needs_review';
  mount(root, html`
    <header class="decision-header">
      <a class="decision-back" href="${staff && d.publication === 'draft' ? '#/queue' : '#/decisions'}">← ${staff && d.publication === 'draft' ? '待核验' : '研判记录'}</a>
      <div class="decision-title-row">
        <h1 tabindex="-1">${d.event.title}</h1>
        <div class="badges">${decisionBadge(d)} ${d.sample ? dataBadge('prototype_demo') : ''}</div>
      </div>
      <div class="decision-header-meta">
        <a href="${projectLink}">${d.project.code} · ${d.project.name}</a>
        <span>事件日期 ${fmtDate(d.event.event_date)}</span><span>版本 v${d.revision}</span>
        <a href="${eventLink}">查看事件 <span aria-hidden="true">↗</span></a>
      </div>
    </header>
    ${d.status === 'needs_review' ? html`<div class="rule-note">项目、事件、规则或时效发生变化，原结论需复核。${staff && d.publication === 'draft' ? html` <a href="${retry}">重新评估</a>` : ''}</div>` : ''}
    ${d.status === 'withdrawn' ? html`<div class="rule-note">撤回原因：${d.withdrawal_reason}${staff ? html` <a href="${retry}">发起新一轮评估</a>` : ''}</div>` : ''}
    <div class="decision-layout">
      <div class="decision-main">
        ${review ? humanReview(d) : ''}
        ${staff && draft && review ? html`<section class="card flat decision-panel decision-publish">
          <div class="work-panel-head"><h2>发布结论</h2><button type="button" class="btn primary" id="publishDecision">发布研判</button></div>
          <p class="muted">${d.sample ? '发布后可在本地工作台查看这条演示研判。' : '发布后，可在项目页和已授权的查询接口读取此版本。'}</p>
        </section>` : ''}
        ${assessmentSummary(d)}
        ${staff && draft ? reviewForm(d) : ''}
      </div>
      <aside class="decision-side" aria-label="研判出处与版本">
        ${decisionSources(d)}
        ${staff ? decisionHistory(history) : ''}
        ${staff && d.publication === 'published' ? html`<details class="card flat decision-panel decision-withdraw">
          <summary>撤回发布</summary>
          <form class="form" id="withdrawForm">
            <label class="field"><span>撤回原因</span><input name="reason" required maxlength="2500" /></label>
            <div><button class="btn danger" type="submit">确认撤回</button></div>
          </form>
        </details>` : ''}
        <dl class="decision-reference"><dt>研判编号</dt><dd class="mono">${d.decision_id}</dd>
          <dt>规则版本</dt><dd class="mono">${d.policy.version}</dd></dl>
      </aside>
    </div>`);
  const path = '/v1/decisions/' + encodeURIComponent(id);
  const submit = async (button, route, body, message) => {
    button.disabled = true;
    try {
      await api(path + '/' + route, { method: 'POST', body: { revision: d.revision, ...body } });
      toast(message);
      const current = parseHash();
      if (current.name === 'decisions' && current.params.id === id) {
        await refreshPage();
        root.querySelector('h1')?.focus();
        window.scrollTo(0, 0);
      }
    } catch (err) { toast(err.message, 'error'); }
    finally { button.disabled = false; }
  };
  const form = root.querySelector('#reviewForm');
  if (form) {
    const select = form.elements.outcome;
    const toggle = () => {
      const show = select.value === 'confirmed';
      form.querySelector('#reviewEvidence').hidden = !show;
      form.querySelectorAll('#reviewEvidence input, #reviewEvidence textarea').forEach((el) => { el.required = show; });
    };
    select.addEventListener('change', toggle);
    toggle();
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const f = new FormData(form);
      const confirmed = f.get('outcome') === 'confirmed';
      submit(e.submitter, 'review', {
        outcome: f.get('outcome'), note: f.get('note'),
        relationship: confirmed ? [{ kind: f.get('kind'), detail: f.get('relationship_detail'), reference: f.get('relationship_ref') }] : [],
        disruption: confirmed ? { detail: f.get('disruption_detail'), reference: f.get('disruption_ref') } : null,
      }, '已保存核验');
    });
  }
  root.querySelector('#publishDecision')?.addEventListener('click', (e) => submit(e.currentTarget, 'publish', {}, '研判已发布'));
  root.querySelector('#withdrawForm')?.addEventListener('submit', (e) => {
    e.preventDefault();
    submit(e.submitter, 'withdraw', { reason: new FormData(e.target).get('reason') }, '研判已撤回');
  });
}

export async function render(root, params) {
  if (params.id) return detail(root, params.id);
  const records = await api('/v1/decisions');
  const size = 15;
  const page = Math.min(pageNumber(params.page), Math.max(1, Math.ceil(records.length / size)));
  const visible = records.slice((page - 1) * size, page * size);
  mount(root, html`<div class="page-head"><div><h1>研判记录</h1><p>查看事件对项目的可能影响、核验依据和发布版本。</p></div>
    ${can('analyst') ? html`<div class="right"><a class="btn primary" href="#/assess">发起研判</a></div>` : ''}</div>
    <section class="card flat">${decisionList(visible)}${pageLinks('decisions', params, page, size, records.length)}</section>`);
}
