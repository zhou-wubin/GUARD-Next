const $ = (id) => document.getElementById(id);
const newsList = $('news-list');
const countryFilter = $('country-filter');
const search = $('news-search');
const refresh = $('refresh-news');
const more = $('load-more');
let items = [];
const initial = new URLSearchParams(location.search);
search.value = (initial.get('q') || '').slice(0,100);
let requestedCountry = initial.get('country');
const clear = $('clear-public');
const initialSize = matchMedia('(max-width: 680px)').matches ? 3 : 8;
let pageSize = initialSize;
let loading = false;
let failed = false;
function node(tag, className, value) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (value != null) el.textContent = value;
  return el;
}
function dateText(value, withTime = false) {
  const date = new Date(value);
  if (!value || Number.isNaN(date.getTime())) return '时间待更新';
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', year:'numeric', month: '2-digit', day: '2-digit',
    ...(withTime ? { hour: '2-digit', minute: '2-digit', hour12: false } : {}),
  }).format(date);
}
function externalLink(text, url) {
  const link = node('a', '', text);
  try {
    const parsed = new URL(url);
    if (!['https:', 'http:'].includes(parsed.protocol) || parsed.username || parsed.password) return node('span', '', text);
    link.href = parsed.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
  } catch (_) { return node('span', '', text); }
  return link;
}
function newsCard(item, index) {
  const article = node('article', 'news-card');
  article.append(node('span', 'news-number', String(index + 1).padStart(2, '0')));
  const body = node('div', 'news-content');
  const meta = node('div', 'news-meta');
  const time = node('time', '', dateText(item.published_at || item.fetched_at));
  time.dateTime = item.published_at || item.fetched_at;
  meta.append(node('span', 'country-tag', item.country_name), time);
  const title = node('h3'); title.append(externalLink(item.title, item.url));
  const footer = node('div', 'news-card-footer');
  footer.append(node('span', '', item.source), externalLink('原文 ↗', item.url));
  body.append(meta, title, footer); article.append(body); return article;
}
function render() {
  const term = search.value.trim().toLocaleLowerCase();
  const selected = countryFilter.value;
  clear.hidden = !term && !selected && !requestedCountry;
  const url = new URL(location.href);
  for (const [key, value] of [['q', search.value.trim()], ['country',selected || requestedCountry]]) {
    if (value) url.searchParams.set(key,value); else url.searchParams.delete(key);
  }
  if (url.href !== location.href) history.replaceState(null,'',url);
  const filtered = items.filter((item) => (!(selected || requestedCountry) || item.country === (selected || requestedCountry))
    && (!term || [item.title, item.original_title, item.source, item.country_name].join(' ').toLocaleLowerCase().includes(term)));
  newsList.replaceChildren(...filtered.slice(0, pageSize).map(newsCard));
  $('news-status').hidden = filtered.length > 0;
  if (!filtered.length) $('news-status').textContent = failed ? '资讯暂时未能加载，请点击“刷新资讯”重试。'
    : term || selected || requestedCountry ? '没有匹配的公开资讯，可以调整关键词或选择其他国家。'
      : '公开资讯正在更新，稍后再来看看。可以先浏览精选采购。';
  $('news-count').textContent = filtered.length ? `当前显示 ${Math.min(pageSize, filtered.length)} / ${filtered.length} 条近期公开动态` : '仅展示已设置为公开的信源';
  more.hidden = pageSize >= filtered.length;
}
async function load() {
  if (loading) return;
  loading = true; refresh.disabled = true; newsList.setAttribute('aria-busy', 'true');
  try {
    const response = await fetch('/api/public/news?limit=60', { credentials: 'omit', signal: AbortSignal.timeout(15000) });
    if (!response.ok) throw new Error('unavailable');
    const data = await response.json();
    if (!Array.isArray(data.items) || !Array.isArray(data.countries)) throw new Error('invalid response');
    const selected = countryFilter.value || requestedCountry;
    countryFilter.replaceChildren(new Option('全部国家', ''), ...data.countries.map((c) => new Option(c.name, c.code)));
    if (selected) {
      if (!data.countries.some(c=>c.code===selected)) countryFilter.add(new Option('所选国家暂无动态',selected));
      countryFilter.value = selected;
      requestedCountry = null;
    }
    items = data.items; failed = false;
    $('source-count').textContent = String(data.source_count);
    $('country-count').textContent = String(data.countries.length);
    $('last-update').textContent = data.updated_at ? dateText(data.updated_at, true) : '等待采集';
    $('source-preview').textContent = data.sources?.slice(0, 3).map((s) => s.name).join(' · ') || '公开资讯保留原始来源';
  } catch (_) {
    failed = !items.length;
    if (!items.length) $('source-preview').textContent = '公开资讯保留原始来源';
    if (items.length) $('last-update').textContent = '更新暂缓';
  } finally {
    loading = false; refresh.disabled = false; newsList.setAttribute('aria-busy', 'false'); render();
  }
}
for (const input of [countryFilter, search]) input.addEventListener('input', () => { pageSize = initialSize; render(); });
clear.addEventListener('click',()=>{search.value='';countryFilter.value='';requestedCountry=null;pageSize=initialSize;render();search.focus();});
more.addEventListener('click', () => { pageSize += 10; render(); });
refresh.addEventListener('click', load);
document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
setInterval(() => { if (!document.hidden) load(); }, 5 * 60 * 1000);
load();
