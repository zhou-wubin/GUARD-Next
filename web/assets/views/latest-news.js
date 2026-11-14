import { api, fmtDate, html, mount, safeUrl } from '../core.js';

export async function loadLatestNews(section, country = '') {
  if (!section) return;
  const path = country ? `/news/latest?country=${encodeURIComponent(country)}` : '/news/latest';
  const body = section.querySelector('[data-news-body]');
  const status = section.querySelector('[data-news-status]');
  const button = section.querySelector('button');
  let refreshing = false;
  let hasData = false;
  async function refresh() {
    if (refreshing) return;
    refreshing = true;
    button.disabled = true;
    try {
      const data = await api(path);
      status.textContent = data.last_checked_at ? `最近成功采集 ${fmtDate(data.last_checked_at, true)}` : '';
      mount(body, data.items.length ? html`<div class="list">${data.items.map((item) => html`
        <article class="item">
          <div class="meta"><span>${item.domain}${item.published_at ? ' · ' + fmtDate(item.published_at, true) : ''}</span>
            ${item.event_id ? html`<a href="#/events?id=${item.event_id}">关联事件</a>` : ''}</div>
          <h3 class="item-title"><a href="${safeUrl(item.url)}" target="_blank" rel="noopener noreferrer">${item.title} ↗</a></h3>
        </article>`)}</div>` : html`<p class="small muted">暂无入库新闻。</p>`);
      hasData = true;
    } catch {
      status.textContent = '读取失败，可以重试';
      if (!hasData) mount(body, html`<p class="small muted">暂时无法读取新闻。</p>`);
    } finally {
      button.disabled = false;
      refreshing = false;
    }
  }
  button.addEventListener('click', refresh);
  await refresh();
  if (!section.isConnected) return;
  const observer = new MutationObserver(() => {
    if (!section.isConnected) {
      clearInterval(timer);
      observer.disconnect();
    }
  });
  const timer = setInterval(() => {
    if (!document.hidden) refresh();
  }, 60_000);
  observer.observe(section.closest('#view'), { childList: true });
}

export const latestNewsSection = () => html`
  <section class="card flat" data-latest-news>
    <div class="section-head"><div><h2>最新新闻</h2><span class="small muted" data-news-status aria-live="polite"></span></div>
      <button class="btn sm" type="button">刷新</button></div>
    <div data-news-body><p class="small muted">正在读取新闻…</p></div>
  </section>`;
