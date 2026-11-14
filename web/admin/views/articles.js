import { api, fmtDate, html, mount, navigate, options, safeUrl } from '../admin.js';
import { pageLinks, pageNumber } from '/assets/lists.js';

const PAGE_SIZE = 20;
const date = (article) => fmtDate(article.published_at || article.fetched_at, true);

function originalLink(article) {
  return html`<a class="btn sm" href="${safeUrl(article.url)}" target="_blank" rel="noopener noreferrer">打开原文 ↗</a>`;
}

export async function render(root, params) {
  const filters = { source_id: params.source_id || '', q: params.q || '' };
  if (params.id) {
    const article = await api(`/admin/articles/${encodeURIComponent(params.id)}`);
    const back = new URLSearchParams({ ...filters, page: pageNumber(params.page) });
    const hasChinese = article.title_zh || article.summary_zh;
    const alreadyChinese = article.language === 'zh';
    mount(root, html`
      <div class="page-head"><div><a href="#/articles?${back}">← 返回采集文章</a>
        <h1>${article.title_zh || article.title}</h1>
        <p>${article.source || article.domain} · ${date(article)}</p></div>
        <div class="right">${originalLink(article)}</div></div>
      <div class="grid-2 align-start">
        <section class="card"><div class="section-head"><h2>原文</h2></div>
          <h3>${article.title}</h3>
          ${article.summary && article.content ? html`<p class="muted">${article.summary}</p>` : ''}
          ${article.content || article.summary ? html`<p style="white-space:pre-wrap;overflow-wrap:anywhere">${article.content || article.summary}</p>` : html`<p class="muted">本地只有原标题，可打开原站阅读。</p>`}
          ${article.content ? '' : article.summary ? html`<p class="small muted">上方是已入库的原文摘要。全文可到原站阅读。</p>` : ''}
        </section>
        <section class="card"><div class="section-head"><h2>中文标题与摘要</h2></div>
          ${hasChinese || alreadyChinese ? html`<h3>${article.title_zh || (alreadyChinese ? article.title : '')}</h3>
            <p style="white-space:pre-wrap;overflow-wrap:anywhere">${article.summary_zh || (alreadyChinese ? article.summary : '') || '暂无中文摘要。'}</p>`
      : html`<p class="muted">这篇文章暂未生成中文标题和摘要。</p>`}
          ${!alreadyChinese && (!article.title_zh || ((article.summary || article.content) && !article.summary_zh)) ? html`
            <button class="btn sm" type="button" data-generate-chinese>生成中文</button>
            <p class="small muted" data-chinese-status aria-live="polite">使用已配置的模型生成并保存。</p>` : ''}
        </section>
      </div>`);
    const button = root.querySelector('[data-generate-chinese]');
    button?.addEventListener('click', async () => {
      const status = root.querySelector('[data-chinese-status]');
      button.disabled = true;
      status.textContent = '正在生成…';
      try {
        await api(`/admin/articles/${article.id}/chinese`, { method: 'POST' });
        if (button.isConnected) navigate('articles', params);
      } catch (error) {
        status.textContent = error.message;
        button.disabled = false;
      }
    });
    return;
  }

  const page = pageNumber(params.page);
  const query = new URLSearchParams({ offset: (page - 1) * PAGE_SIZE });
  for (const [key, value] of Object.entries(filters)) if (value) query.set(key, value);
  const [sources, data] = await Promise.all([api('/admin/sources'), api(`/admin/articles?${query}`)]);
  mount(root, html`
    <div class="page-head"><div><h1>采集文章</h1><p>数据库中符合条件的文章共 ${data.total} 篇。</p></div></div>
    <form class="card flat filters" id="articleFilters">
      <label>信源 <select name="source_id">${options(Object.fromEntries(sources.map((s) => [String(s.id), s.name])), filters.source_id, { blank: '全部信源' })}</select></label>
      <input name="q" value="${filters.q}" placeholder="搜索原标题或中文标题" aria-label="搜索标题" />
      <button class="btn sm" type="submit">查询</button>
    </form>
    ${data.items.length ? html`<div class="list">${data.items.map((article) => {
    const detail = new URLSearchParams({ ...filters, page, id: article.id });
    return html`<article class="item">
        <div class="meta"><span>${article.source || article.domain} · ${date(article)}</span></div>
        <h3 class="item-title"><a href="#/articles?${detail}">${article.title_zh || article.title}</a></h3>
        ${article.title_zh ? html`<p class="muted small">${article.title}</p>` : ''}
      </article>`;
  })}</div>` : html`<div class="card flat"><p class="muted">没有符合条件的文章。</p></div>`}
    ${pageLinks('articles', filters, page, PAGE_SIZE, data.total)}`);
  root.querySelector('#articleFilters').addEventListener('submit', (event) => {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    navigate('articles', Object.fromEntries([...values].map(([key, value]) => [key, value.trim()]).filter(([, value]) => value)));
  });
}
