export const $ = (id) => document.getElementById(id);
export function node(tag, cls, text) { const el = document.createElement(tag); if (cls) el.className = cls; if (text != null) el.textContent = text; return el; }
export function link(text, url, external = false, cls = '') {
  const a = node('a', cls, text);
  try { const parsed = new URL(url, location.origin); if (!['http:','https:'].includes(parsed.protocol) || parsed.username || parsed.password) return node('span',cls,text); a.href = parsed.href; if (external) { a.target='_blank'; a.rel='noopener noreferrer'; } } catch (_) { return node('span',cls,text); } return a;
}
export async function api(path, options = {}) {
  const response = await fetch(path, {credentials:'same-origin',signal:AbortSignal.timeout(20000),...options,headers:{'Content-Type':'application/json',...(options.method && options.method !== 'GET' ? {'X-QS':'1'} : {}),...options.headers}});
  const data = response.status === 204 ? null : await response.json();
  if (!response.ok) { const error = new Error(typeof data?.detail === 'string' ? data.detail : '请求未完成，请检查输入并重试'); error.status=response.status; throw error; }
  return data;
}
export function dateText(value) { const date = value ? new Date(value) : null; return date && !Number.isNaN(date.getTime()) ? new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(date) : '未提供'; }
export const timingLabels = {upcoming:'即将举办',ongoing:'正在进行',ended:'已结束',on_demand:'在线课程入口',undated:'具体排期待核实'};
export function contentCard(item) {
  const card=node('article','directory-card'); const tags=node('div','tag-row');
  for (const text of [item.kind_name,item.authorship==='original'?'GUARD 原创整理':'外部参考',item.visibility==='member'?'会员内容':null].filter(Boolean)) tags.append(node('span','tag',text));
  const title=node('h3');title.append(link(item.title,'/library/'+encodeURIComponent(item.slug)));
  card.append(tags,title,node('p','',item.summary));
  if (item.event_start) card.append(node('time','',item.event_start+(item.event_end && item.event_end!==item.event_start?' — '+item.event_end:'')));
  else if (['training','conference','exhibition'].includes(item.kind)) card.append(node('p','',timingLabels[item.timing]));
  card.append(node('p','', [item.country_name,item.industry,item.venue].filter(Boolean).join(' · ')),link('查看资料与来源 →','/library/'+encodeURIComponent(item.slug),false,'card-link'));return card;
}
export function download(name,text,type='text/plain;charset=utf-8') { const url=URL.createObjectURL(new Blob([text],{type}));const a=node('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000); }
