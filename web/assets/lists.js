import { html } from './core.js';

export function listPreview(items, render, { size = 3, label = '查看更多' } = {}) {
  const remaining = items.length - size;
  return html`${render(items.slice(0, size))}${remaining > 0 ? html`
    <details class="list-more"><summary>${label} · 还有 ${remaining} 条</summary>
      ${render(items.slice(size))}</details>` : ''}`;
}

export function pageNumber(value) {
  const number = Number(value);
  return Number.isSafeInteger(number) && number > 0 ? number : 1;
}

export function pageLinks(route, params, page, size, total) {
  if (total <= size) return '';
  const pages = Math.ceil(total / size);
  const href = (next) => {
    const query = new URLSearchParams(params);
    query.delete('id');
    if (next === 1) query.delete('page');
    else query.set('page', next);
    return `#/${route}?${query}`;
  };
  return html`<nav class="list-pager" aria-label="列表分页">
    <span class="small muted">${(page - 1) * size + 1}–${Math.min(page * size, total)} / ${total} 条</span>
    <div>${page > 1 ? html`<a class="btn sm" href="${href(page - 1)}">上一页</a>` : ''}
      ${page < pages ? html`<a class="btn sm" href="${href(page + 1)}" aria-label="查看更多，下一页">查看更多 →</a>` : ''}</div>
  </nav>`;
}
