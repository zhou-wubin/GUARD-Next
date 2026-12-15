import {$,node,link,api,dateText,contentCard,timingLabels} from './product-core.js';
const pages={
  investment:['investment','投资机会','查找有公开来源的投资项目，或按国家、产业和运营商筛选园区，比较选址条件。'],
  risk:['risk','风险监测','查阅已发布的风险观察和近期公开报道。定向监测须单独确认对象、范围和服务周期。'],
  guides:['guide','国别指南','围绕市场进入、经营环境和实际问题积累国别资料。自编指南与外部参考分别标注。'],research:['research','研究报告','围绕国别、行业和项目形成专题研究，逐步积累 GUARD 自编内容。'],procedures:['procedure','办事参考','按事项和适用地区整理办理线索，保留主管机构、来源与更新时间。'],training:['training','出海学院','查找出口、采购、供应链和项目实务学习入口。具体排期、资格与费用以主办方为准。'],events:['activities','会议与展览','发现参会、观展和参展线索，按国家、类型与日期查找下一次业务连接。']};
const parts=location.pathname.split('/').filter(Boolean);const detail=parts[0]==='library';
let page=pages[parts[0]] || pages.guides,offset=0,serial=0;
const sections={
  guides:[['国别指南','guides'],['研究报告','research'],['办事参考','procedures']],
  training:[['培训课程','training'],['会议与展览','events']],
  investment:[['找投资项目','investment'],['找园区与对比','parks']],
  risk:[['风险观察','risk'],['设置关注国家','member#preferences'],['申请项目监测','member?service=monitoring#services']]
};
function related(key, country=''){
  const group=Object.keys(sections).find(k=>sections[k].some(([,path])=>path===key));
  if(!group) return;
  const nav=$('channel-links');
  nav.hidden=false;
  nav.replaceChildren(...sections[group].map(([label,path])=>{
    const a=link(label,'/'+path+(country&&path!=='parks'&&!path.startsWith('member')?'?country='+encodeURIComponent(country):''));
    if(path===key)a.setAttribute('aria-current','page');
    return a;
  }));
  document.querySelector('.product-header nav a[href="/'+group+'"]')?.setAttribute('aria-current','page');
}

async function context(key,country,request){
  const root=$('channel-context');
  root.hidden=true;
  root.replaceChildren();
  if(!['guides','investment','risk'].includes(key))return;
  const iso=country?.code || '';
  const params=iso?'?country='+encodeURIComponent(iso):'';
  root.hidden=false;
  const top=node('div','front-heading');
  const box=node('div','channel-items');
  root.append(top,box);
  if(key==='risk'){
    top.append(node('h2','','公开报道线索'),link('全部动态 →','/'+params+'#news'));
    root.append(node('p','coverage-note','从近期公开报道的标题中匹配政策、汇率、供应和经营中断等关键词。仅供核对原文，未匹配到报道不代表没有风险。'));
    try{
      const feed=await api('/api/public/news?limit=60');
      if(request!==serial)return;
      const terms=/政策|关税|罢工|中断|违约|风险|汇率|通胀|制裁|停电|封锁|洪灾|短缺|延误|inflation|strike|disruption|tariff|outage|shortage|sanction|currency|flood|default|grève|pénurie|inondation/i;
      const items=feed.items.filter(x=>(!iso||x.country===iso)&&terms.test(x.title+' '+x.original_title));
      for(const x of items.slice(0,4)){
        const a=link(x.title,x.url,true);
        a.append(node('small','',x.country_name+' · '+x.source+' · '+dateText(x.published_at||x.fetched_at)));
        box.append(a);
      }
      if(!items.length)box.append(node('p','coverage-note','暂无匹配报道，可调整国家或查看全部动态。'));
    }catch{box.textContent='公开报道暂时无法读取。';}
    return;
  }
  const parkQuery=country?.iso2?'?country='+encodeURIComponent(country.iso2):'';
  top.append(node('h2','',country?country.name+' · 园区资料':'园区选址'),link('筛选与对比 →','/parks'+parkQuery));
  if(iso&&!country?.iso2){box.textContent='本地区暂无对应园区索引。';return;}
  if(key==='investment')$('channel-links').lastElementChild.href='/parks'+parkQuery;
  try{
    const data=await api('/api/public/parks'+(parkQuery?parkQuery+'&':'?')+'limit=3');
    if(request!==serial)return;
    for(const park of data.items){
      const a=link(park.name,'/parks/'+encodeURIComponent(park.id));
      a.append(node('small','',park.country_zh+' · '+park.status_summary));
      box.append(a);
    }
    if(!data.items.length)box.append(node('p','coverage-note','目前没有收录该国的园区资料。'));
    root.append(node('p','coverage-note','目录中有 '+data.total+' 条非历史记录，整理日期 '+data.snapshot_date+'。'),
      link(key==='guides'?'查看投资项目 →':'查阅国别指南 →',(key==='guides'?'/investment':'/guides')+params));
  }catch{box.textContent='园区资料暂时无法读取，请在园区目录重试。';}
}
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
  $('channel-context').hidden=true;
  const request=++serial;const query=new URLSearchParams({kind:page[0],limit:'12',offset:String(offset)});
  for(const [key,input]of Object.entries(filters)) if(input.value.trim()) query.set(key,input.value.trim());
  if(parts[0]==='events') query.set('kind',$('catalog-kind').value);
  if(['events','training'].includes(parts[0])) query.set('timing',$('catalog-timing').value);
  $('catalog-results').setAttribute('aria-busy','true');$('catalog-count').textContent='正在读取…';
  try {
    const data=await api('/api/public/content?'+query);if(request!==serial)return;
    const selected=filters.country.value;filters.country.replaceChildren(new Option('全部国家',''),...data.countries.map(c=>new Option(c.name,c.code)));if(selected&&!data.countries.some(c=>c.code===selected))filters.country.append(new Option(selected+'（本栏暂无条目）',selected));filters.country.value=selected;
    syncCatalogUrl();
    related(parts[0],selected);
    context(parts[0],data.countries.find(c=>c.code===selected)||(selected?{code:selected,name:selected}:null),request);
    $('catalog-results').replaceChildren(...data.items.map(contentCard));$('catalog-count').textContent=`${data.total} 条资料与线索`;
    if (['investment','risk'].includes(parts[0])) {
      $('catalog-count').textContent=(parts[0]==='investment'?'公开投资项目':'已发布风险观察')+' · '+data.total+' 条';
    }
    if (!data.items.length && ['investment','risk'].includes(parts[0])) {
      $('catalog-results').append(node('p','coverage-note',parts[0]==='investment'?'当前没有符合条件的已发布投资项目。可先比较园区或提出投资调研需求。':'当前没有符合条件的已发布观察。可先查阅上方公开报道。'),
        link(parts[0]==='investment'?'提出投资调研需求 →':'了解监测评估 →',parts[0]==='investment'?'/member?service=research&topic=投资选址#services':'/services',false,'text-link'));
    } else if(!data.items.length) $('catalog-results').append(node('p','coverage-note',filters.authorship.value==='original'?'GUARD 原创内容正在整理，发布后会出现在这里。可以先切换到外部参考。':'暂无符合条件的内容，可以调整国家、主题或时间条件。'));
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
    if(item.locked){const box=node('div','member-invitation');box.append(node('p','','完整正文为会员内容，申请开通后阅读。'),link('查看研究权益 ↗','/member#account',false,'button'));article.append(box);}
    else{if(item.body)article.append(node('div','article-body',item.body));if(item.source_url)article.append(link(item.authorship==='original'?'查看引用来源 ↗':'前往原始资料 / 主办方页面 ↗',item.source_url,true,'button'));if(item.authorship==='reference')article.append(node('p','coverage-note','本页为外部资料或活动线索索引，未将第三方资料作为 GUARD 原创。报名、付费与参展请自行核对原始页面。'));}
    const key=Object.keys(pages).find(key=>pages[key][0]===item.kind)||(['conference','exhibition'].includes(item.kind)?'events':'guides');related(key,item.country);
    if(['risk','investment'].includes(item.kind)){
      const target=new URLSearchParams({service:item.kind==='risk'?'monitoring':'research',entry:item.slug});
      article.append(link(item.kind==='risk'?'申请监测评估 →':'委托项目研究 →','/member?'+target+'#services',false,'text-link'));
    }
    let backUrl='/'+key;try{const s=sessionStorage.getItem('guard-catalog-back-'+key);if(s&&s.startsWith('/'+key))backUrl=s;}catch{}article.append(node('p'),link('← 返回栏目',backUrl,false,'editorial-back'));
  }catch(err){$('catalog-description').textContent=err.status===404?'内容不存在或尚未发布。':'内容暂时无法读取。';}
}
if(detail)loadDetail();else{
  related(parts[0]);
  document.title=page[1]+' · GUARD';$('page-path-current').textContent=page[1];$('catalog-title').textContent=page[1];$('catalog-description').textContent=page[2];
  if(parts[0]==='events')$('catalog-timing').querySelector('option[value="on_demand"]').remove();
  $('catalog-kind').hidden=parts[0]!=='events';$('catalog-timing').hidden=!['events','training'].includes(parts[0]);
  $('catalog-filters').addEventListener('submit',e=>{e.preventDefault();offset=0;load();});for(const input of [filters.country,filters.authorship,$('catalog-kind'),$('catalog-timing')])input.addEventListener('change',()=>{offset=0;load();});
  $('catalog-prev').addEventListener('click',()=>{offset=Math.max(0,offset-12);load();});$('catalog-next').addEventListener('click',()=>{offset+=12;load();});load();
}
