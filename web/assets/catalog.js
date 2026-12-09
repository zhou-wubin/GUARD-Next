import {$,node,link,api,dateText,contentCard,timingLabels} from './product-core.js';
const pages={guides:['guide','国别指南','围绕市场进入、经营环境和实际问题积累国别资料。自编指南与外部参考分别标注。'],research:['research','研究报告','围绕国别、行业和项目形成专题研究，逐步积累 GUARD 自编内容。'],procedures:['procedure','办事参考','按事项和适用地区整理办理线索，保留主管机构、来源与更新时间。'],training:['training','培训与课程','查找出口、采购、供应链和项目实务学习入口。具体排期、资格与费用以主办方为准。'],events:['activities','会议与展览','发现参会、观展和参展线索，按国家、类型与日期查找下一次业务连接。']};
const parts=location.pathname.split('/').filter(Boolean);const detail=parts[0]==='library';
let page=pages[parts[0]] || pages.guides,offset=0,serial=0;
const filters={q:$('catalog-search'),country:$('catalog-country'),authorship:$('catalog-authorship')};
const initialParams=new URLSearchParams(location.search);
const initialCountry=initialParams.get('country');if(/^[A-Z]{3}$/.test(initialCountry||'')){filters.country.append(new Option(initialCountry,initialCountry));filters.country.value=initialCountry;}
if(initialParams.get('q'))filters.q.value=initialParams.get('q');
if(['original','reference'].includes(initialParams.get('authorship')))filters.authorship.value=initialParams.get('authorship');
if(parts[0]==='events'&&['activities','conference','exhibition'].includes(initialParams.get('kind')))$('catalog-kind').value=initialParams.get('kind');
if(['events','training'].includes(parts[0])&&['all','upcoming','ended','on_demand'].includes(initialParams.get('timing')))$('catalog-timing').value=initialParams.get('timing');
if(/^\d+$/.test(initialParams.get('offset')||''))offset=Number(initialParams.get('offset'));
function syncCatalogUrl(){
  const u=new URLSearchParams();
  for(const [k,el]of Object.entries(filters))if(el.value.trim())u.set(k,el.value.trim());
  if(parts[0]==='events'&&$('catalog-kind').value!=='activities')u.set('kind',$('catalog-kind').value);
  if(['events','training'].includes(parts[0])&&$('catalog-timing').value!=='all')u.set('timing',$('catalog-timing').value);
  if(offset>0)u.set('offset',String(offset));
  const target='/'+parts[0]+(u.toString()?'?'+u:'');
  history.replaceState(null,'',target);
  try{sessionStorage.setItem('guard-catalog-back-'+parts[0],target);}catch{}
}
async function load() {
  const request=++serial;const query=new URLSearchParams({kind:page[0],limit:'12',offset:String(offset)});
  for(const [key,input]of Object.entries(filters)) if(input.value.trim()) query.set(key,input.value.trim());
  if(parts[0]==='events') query.set('kind',$('catalog-kind').value);
  if(['events','training'].includes(parts[0])) query.set('timing',$('catalog-timing').value);
  $('catalog-results').setAttribute('aria-busy','true');$('catalog-count').textContent='正在读取…';
  try {
    const data=await api('/api/public/content?'+query);if(request!==serial)return;
    const selected=filters.country.value;filters.country.replaceChildren(new Option('全部国家',''),...data.countries.map(c=>new Option(c.name,c.code)));if(selected&&!data.countries.some(c=>c.code===selected))filters.country.append(new Option(selected+'（本栏暂无条目）',selected));filters.country.value=selected;
    syncCatalogUrl();
    $('catalog-results').replaceChildren(...data.items.map(contentCard));$('catalog-count').textContent=`${data.total} 条资料与线索`;
    if(!data.items.length) $('catalog-results').append(node('p','coverage-note',filters.authorship.value==='original'?'GUARD 原创内容正在整理，发布后会出现在这里。可以先切换到外部参考。':'暂无符合条件的内容，可以调整国家、主题或时间条件。'));
    $('catalog-prev').hidden=!offset;$('catalog-next').hidden=offset+12>=data.total;$('catalog-page').textContent=data.total?`${offset+1}–${Math.min(offset+12,data.total)} / ${data.total}`:'';
  }catch(_){$('catalog-count').textContent='暂时无法读取，请稍后重试。';}finally{if(request===serial)$('catalog-results').setAttribute('aria-busy','false');}
}
async function loadDetail(){
  $('catalog-listing').hidden=true;$('catalog-detail').hidden=false;$('catalog-title').textContent='内容详情';$('page-path-current').textContent='内容详情';$('catalog-description').textContent='正在读取…';
  try{
    const item=await api('/api/public/content/'+encodeURIComponent(parts[1]||''));page=Object.values(pages).find(p=>p[0]===item.kind)||pages.events;
    document.title=item.title+' · GUARD';$('catalog-title').textContent=item.title;$('catalog-description').textContent=item.summary;
    const article=$('catalog-detail');const meta=node('p','coverage-note',[item.kind_name,item.authorship==='original'?`GUARD 原创整理 · ${item.author}`:`外部参考 · ${item.source_name}`,item.visibility==='member'?'会员内容':'公开内容'].join(' · '));article.append(meta);
    const facts=node('dl');for(const [label,value]of [['国家 / 地区',item.country_name],['行业',item.industry],['活动日期',item.event_start?item.event_start+(item.event_end?' — '+item.event_end:''):null],['排期状态',['training','conference','exhibition'].includes(item.kind)?timingLabels[item.timing]:null],['地点',item.venue],['主办 / 机构',item.organizer],['参与方式',item.participation],['报名截止',item.deadline],['原始发布日期',item.source_date],['编辑更新',dateText(item.updated_at)],['自动连通检查',item.checked_at?dateText(item.checked_at):'尚未检查']])if(value)facts.append(node('dt','',label),node('dd','',value));article.append(facts);
    if(item.source_check_status==='changed')article.append(node('p','coverage-note','原始页面检测到变化，正在复核，请同时核对主办方或发布机构的最新说明。'));
    if(item.locked){const box=node('div','member-invitation');box.append(node('p','','完整正文为会员内容，申请开通后阅读。'),link('进入会员工作台 ↗','/member',false,'button'));article.append(box);}
    else{if(item.body)article.append(node('div','article-body',item.body));if(item.source_url)article.append(link(item.authorship==='original'?'查看引用来源 ↗':'前往原始资料 / 主办方页面 ↗',item.source_url,true,'button'));if(item.authorship==='reference')article.append(node('p','coverage-note','本页为外部资料或活动线索索引，未将第三方资料作为 GUARD 原创。报名、付费与参展请自行核对原始页面。'));}
    const key=Object.keys(pages).find(key=>pages[key][0]===item.kind)||(['conference','exhibition'].includes(item.kind)?'events':'guides');let backUrl='/'+key;try{const s=sessionStorage.getItem('guard-catalog-back-'+key);if(s&&s.startsWith('/'+key))backUrl=s;}catch{}article.append(node('p'),link('← 返回栏目',backUrl,false,'editorial-back'));
  }catch(err){$('catalog-description').textContent=err.status===404?'内容不存在或尚未发布。':'内容暂时无法读取。';}
}
if(detail)loadDetail();else{
  document.title=page[1]+' · GUARD';$('page-path-current').textContent=page[1];$('catalog-title').textContent=page[1];$('catalog-description').textContent=page[2];
  if(parts[0]==='events')$('catalog-timing').querySelector('option[value="on_demand"]').remove();
  $('catalog-kind').hidden=parts[0]!=='events';$('catalog-timing').hidden=!['events','training'].includes(parts[0]);
  $('catalog-filters').addEventListener('submit',e=>{e.preventDefault();offset=0;load();});for(const input of [filters.country,filters.authorship,$('catalog-kind'),$('catalog-timing')])input.addEventListener('change',()=>{offset=0;load();});
  $('catalog-prev').addEventListener('click',()=>{offset=Math.max(0,offset-12);load();});$('catalog-next').addEventListener('click',()=>{offset+=12;load();});load();
}
