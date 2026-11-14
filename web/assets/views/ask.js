import { badge, country, dataBadge, fmtDate, html, safeUrl } from '../app.js';

export function evidenceList(items) {
  return items.map((item, i) => html`<article class="ask-evidence">
    <div class="meta"><span class="ask-reference">[${i + 1}]</span>${badge(item.category)}
      ${item.freshness === 'history' ? badge('历史背景', 'amber') : ''}
      ${dataBadge(item.data_status)} <span>${item.countries.map(country).join('、')} · ${fmtDate(item.date)}</span></div>
    <h3><a href="${item.href}">${item.title}</a></h3>
    <p class="small muted">${item.status}</p>
    ${item.summary ? html`<p class="ask-excerpt">${item.summary}</p>` : ''}
    ${item.sources.length ? html`<ul class="ask-originals">${item.sources.map((source) => html`
      <li><a href="${safeUrl(source.url)}" target="_blank" rel="noopener noreferrer">${source.title || '查看原文'} ↗</a></li>`)}</ul>`
      : html`<p class="small muted">这条记录暂无原文链接，可查看 GUARD 记录。</p>`}
  </article>`);
}

