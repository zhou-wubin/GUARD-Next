import { api, badge, can, country, html, mount, safeUrl } from '../app.js';
import { evidenceList } from './ask.js';

function sourceCard(row) {
  return html`<article class="ask-evidence" data-citation="${row.citation}">
    <div class="meta"><span class="ask-reference">[${row.citation}]</span>
      ${badge(row.origin === 'web' ? '官网搜索' : row.source_type === 'internal' ? '本地内部资料' : '本地官方资料')}
      <span>${row.authority} · ${row.reference}</span></div>
    <h3>${row.title}</h3>
    <p class="small muted">${row.effective_from ? '生效：' + row.effective_from : '生效日期未登记'}
      ${row.effective_to ? ' · 截至 ' + row.effective_to : ''}</p>
    <details><summary>${row.origin === 'knowledge' ? '查看资料内容' : '查看检索摘录'}</summary><p class="ask-excerpt">${row.body}</p></details>
    ${row.url ? html`<a href="${safeUrl(row.url)}" target="_blank" rel="noopener noreferrer">查看原文 ↗</a>` : ''}
  </article>`;
}

function catalogCard(catalog) {
  if (!catalog) return '';
  return html`<section class="ask-catalog">
    <p class="small muted">缓存于 ${catalog.cached_on}</p>
    <p class="small muted">目录包含历史版本和扫描识别稿，适合找原文线索。适用日期和条文请以官方发布为准。</p>
    ${catalog.matches.length ? html`<ul class="plain">${catalog.matches.map((item) => html`<li>
      <a href="${safeUrl(item.url)}" target="_blank" rel="noopener noreferrer">${item.title} ↗</a></li>`)}</ul>`
      : html`<p class="small muted">当前关键词没有匹配的文件标题。</p>`}
    <div class="ask-catalog-actions">
      <a class="btn sm" href="${safeUrl(catalog.repository)}" target="_blank" rel="noopener noreferrer">浏览 GitHub 目录 ↗</a>
      ${catalog.publisher_url ? html`<a class="btn sm" href="${safeUrl(catalog.publisher_url)}" target="_blank" rel="noopener noreferrer">前往官方发布站 ↗</a>` : ''}
    </div>
  </section>`;
}

const examples = [
  '肯尼亚增值税登记门槛是多少？',
  '乌干达公司怎么注册？',
  '最近有哪些招标采购线索？',
];

let conversation = [];
let context = null;
let pending = false;
let error = '';
let refreshChat = () => {};

function messageBody(data) {
  if (data.kind === 'clarification') return html`<p>${data.answer}</p>`;
  if (data.kind === 'profile') {
    const p = data.profile;
    return html`<h3>${country(data.country)}</h3><p>${p.region_zh} · 首都 ${p.capital}</p>
      <p>商务语言 ${p.languages} · 货币 ${p.currency}（${p.currency_code}）</p>
      <p>本地法规目录已缓存 ${data.catalog.count} 份。</p>
      <a href="#/atlas?c=${data.country}">查看国别详情与资料入口 →</a>`;
  }
  if (data.kind === 'intel') return html`<p class="ask-scope">${data.intel.scope}</p><p>${data.answer}</p>
    ${data.intel.evidence.length ? html`<details class="ask-details"><summary>查看 GUARD 记录 · ${data.intel.evidence.length}</summary>
      <div class="ask-citations">${evidenceList(data.intel.evidence)}</div></details>` : ''}`;

  const { research, keywords } = data;
  return html`<p class="ask-scope">${country(research.country)} · ${data.topic_label} · ${research.as_of}</p>
    ${keywords.length ? html`<p class="ask-keywords" aria-label="匹配关键词">${keywords.map((word) => badge(word))}</p>` : ''}
    ${data.answer ? html`<p>${data.answer}</p>` : ''}
    ${research.points.length ? html`<ul class="ask-points">${research.points.map((point) => html`<li>${point.text}
      ${point.citations.map((id) => html`<button class="ask-cite" type="button" data-jump="${id}" aria-label="查看依据 ${id}">[${id}]</button>`)}</li>`)}</ul>`
      : research.evidence.length ? html`<ul class="ask-points">${research.evidence.slice(0, 3).map((row) => html`<li>${row.body}
        <button class="ask-cite" type="button" data-jump="${row.citation}" aria-label="查看依据 ${row.citation}">[${row.citation}]</button></li>`)}</ul>` : ''}
    ${[...research.warnings, ...research.gaps].map((text) => html`<p class="small muted">${text}</p>`)}
    ${research.evidence.length ? html`<details class="ask-details" data-sources>
      <summary>依据与出处 · ${research.evidence.length} 条</summary><div class="ask-citations">${research.evidence.map(sourceCard)}</div>
    </details>` : ''}
    ${research.catalog ? html`<details class="ask-details"><summary>GitHub 法规目录 · ${research.catalog.count} 份</summary>
      ${catalogCard(research.catalog)}</details>` : ''}
    ${research.source_links?.length ? html`<details class="ask-details" ${research.evidence.length ? '' : 'open'}>
      <summary>相关资料入口</summary><ul class="plain">${research.source_links.map((item) => html`<li>
        <a href="${safeUrl(item.url)}" target="_blank" rel="noopener noreferrer">${item.label} ↗</a></li>`)}</ul></details>` : ''}`;
}

function transcript() {
  return html`${conversation.length ? conversation.map((turn, index) => html`
    <p class="ask-question">${turn.question}</p>
    ${turn.data ? html`<article class="ask-reply" data-turn="${index}" aria-label="答复">${messageBody(turn.data)}</article>` : ''}
  `) : ''}
  ${pending ? html`<p class="ask-status" role="status"><span aria-hidden="true"></span>正在匹配关键词并查找资料…</p>` : ''}
  ${error ? html`<p class="form-error" role="alert">${error}</p>` : ''}`;
}

export function render(root, params) {
  mount(root, html`<div class="guard-ask-layout"><section class="ask-chat" aria-labelledby="askTitle">
    <header class="ask-chat-head">
      <h1 id="askTitle">专业研究助手 · Ask</h1>
      <div class="actions">${can('admin') ? html`<a href="/admin/#/knowledge" class="btn ghost sm">知识库</a>` : ''}
        <button class="btn ghost sm" id="newAsk" type="button">新对话</button></div>
    </header>
    <div class="ask-log" id="askLog" role="log" aria-label="对话记录" aria-live="polite" tabindex="0" ${conversation.length ? '' : 'hidden'}>${transcript()}</div>
    <div class="ask-compose">
    <p class="ask-welcome" id="askWelcome" ${conversation.length ? 'hidden' : ''}>从一个业务问题开始</p>
    <form class="ask-input" id="askChatForm">
      <textarea name="question" aria-label="输入问题" placeholder="输入问题，或继续追问…" rows="2" minlength="2" maxlength="500" required>${params.q || ''}</textarea>
      <div class="ask-input-actions">
        <details class="ask-options"><summary>资料与模型设置</summary><div class="ask-options-panel">
          <label class="inline-check"><input name="use_model" type="checkbox" /> 用 DeepSeek 整理</label>
          <label class="inline-check"><input name="use_web" type="checkbox" /> 补搜官方网站</label>
          <p class="small muted">模型整理会发送这条问题和公开资料摘录。官网搜索只发送匹配到的公开主题词。</p>
        </div></details>
        <button class="btn primary" type="submit">发送 <span aria-hidden="true">↑</span></button>
      </div>
    </form>
    <p class="small muted ask-mode" role="status">当前仅检索 GUARD 已有资料</p>
    <div class="ask-examples" id="askExamples" aria-label="示例问题" ${conversation.length ? 'hidden' : ''}>${examples.map((example) => html`
      <button class="btn" type="button" data-example="${example}">${example} <span aria-hidden="true">↗</span></button>`)}</div>
    </div>
  </section><aside class="guard-evidence-pane" aria-label="回答依据"><h2>依据与出处</h2><div id="askEvidencePanel"><p class="muted">提出问题后，在这里核对当前答复的资料、日期与原文。</p></div></aside></div>`);
  const form = root.querySelector('#askChatForm');
  const log = root.querySelector('#askLog');
  const input = form.elements.question;
  const submit = form.querySelector('[type=submit]');
  form.addEventListener('change', () => {
    const modes = ['GUARD 已有资料'];
    if (form.elements.use_web.checked) modes.push('官网补搜');
    if (form.elements.use_model.checked) modes.push('DeepSeek 整理');
    root.querySelector('.ask-mode').textContent = modes.join(' · ');
  });
  const reset = root.querySelector('#newAsk');
  const prompts = root.querySelector('#askExamples');
  const welcome = root.querySelector('#askWelcome');
  const sync = (scroll = false) => {
    if (!log.isConnected) return;
    mount(log, transcript());
    const latest=conversation.at(-1)?.data;
    const evidence=root.querySelector('#askEvidencePanel');
    if(latest?.research)mount(evidence,html`${latest.research.evidence.length?latest.research.evidence.map(sourceCard):html`<p class="muted">当前答复没有可引用的资料片段。</p>`}${latest.research.catalog?catalogCard(latest.research.catalog):''}`);
    else if(latest?.intel)mount(evidence,html`${latest.intel.evidence.length?evidenceList(latest.intel.evidence):html`<p class="muted">当前范围没有可引用的记录。</p>`}`);
    else mount(evidence,html`<p class="muted">${pending?'正在查找依据…':'提出问题后，在这里核对资料与原文。'}</p>`);
    log.hidden = conversation.length === 0 && !error;
    welcome.hidden = prompts.hidden = conversation.length > 0;
    submit.disabled = pending;
    reset.disabled = pending || !conversation.length;
    if (scroll) log.scrollTop = log.scrollHeight;
  };
  refreshChat = sync;
  sync();
  reset.addEventListener('click', () => {
    conversation = [];
    context = null;
    error = '';
    input.value = '';
    sync();
    input.focus();
  });
  prompts.addEventListener('click', (event) => {
    const example = event.target.closest('[data-example]');
    if (example) {
      input.value = example.dataset.example;
      input.focus();
    }
  });
  log.addEventListener('click', (event) => {
    const link = event.target.closest('[data-jump]');
    if (!link) return;
    const reply = link.closest('.ask-reply');
    const turn = conversation[Number(reply.dataset.turn)];
    if (!turn?.data?.research) return;
    const sources = root.querySelector('#askEvidencePanel');
    const research = turn.data.research;
    mount(sources, html`<p class="small muted">第 ${Number(reply.dataset.turn)+1} 轮 · ${turn.question}</p>
      ${research.evidence.map(sourceCard)}
      ${research.catalog ? catalogCard(research.catalog) : ''}`);
    const source = [...sources.querySelectorAll('[data-citation]')].find((row) => row.dataset.citation === link.dataset.jump);
    if (!source) return;
    source.classList.add('selected-source');
    const detail = source.querySelector('details');
    detail.open = true;
    detail.querySelector('summary').focus({preventScroll:true});
    source.scrollIntoView({block:'nearest'});
  });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
      event.preventDefault();
      if (!pending) form.requestSubmit();
    }
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const question = input.value.trim();
    if (pending || question.length < 2) return;
    const now = new Date();
    const on = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    const turn = { question, data: null };
    conversation.push(turn);
    input.value = '';
    pending = true;
    error = '';
    sync(true);
    try {
      turn.data = await api('/v1/ask/chat', { method: 'POST', body: {
        question, context, on, use_model: form.elements.use_model.checked, use_web: form.elements.use_web.checked,
      } });
      context = turn.data.context;
    } catch (err) {
      conversation.pop();
      if (!input.value) input.value = question;
      error = err.message;
    } finally {
      pending = false;
      refreshChat(true);
    }
  });
}
