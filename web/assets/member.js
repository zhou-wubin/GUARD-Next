import {$,node,link,api,dateText,download} from './product-core.js';
import {renderServices} from './service-desk.js';
import {renderWorkspace} from './workspace-home.js';
import {renderProjectDesk,assignNotice} from './project-desk.js';
import {updateCard} from './procurement-updates.js';
const filters={q:$('member-query'),country:$('member-country'),category:$('member-category'),status:$('member-status'),due_days:$('member-due')};
const titles={notices:'采购检索',deadlines:'采购截止日历',follows:'采购收藏与跟进',searches:'保存的检索条件',updates:'采购更新'};
const stages={saved:'已收藏',reviewing:'核对资格',participating:'推进参与',dismissed:'暂不跟进'};
let entitlement=null;
let view='overview',offset=0,serial=0,rows=[],lastData=null;
let updateCursor=null,updateNext=null,updateHistory=[];
function button(text,fn,cls='quiet-button'){const b=node('button',cls,text);b.type='button';b.addEventListener('click',fn);return b;}
function currentFilters(){const data={};for(const [key,input]of Object.entries(filters))if(input.value.trim())data[key]=input.value.trim();if(data.due_days)data.due_days=Number(data.due_days);return data;}
function setOptions(select,options,label){const selected=select.value;select.replaceChildren(new Option(label,''),...options.map(x=>new Option(x.name,x.code)));select.value=selected;}
function metrics(data){
  $('member-stats').replaceChildren(...[['收录公告',data.stats.all],['招标 / 预告',data.stats.active],['7 天内截止',data.stats.due_soon],['已授标',data.stats.awarded]].map(([text,num])=>{const item=node('article');item.append(node('span','',text),node('strong','',num));return item;}));
  const chart=node('section','member-chart');chart.append(node('h3','','公告国别分布'));const max=Math.max(1,...data.by_country.map(c=>c.count));
  for(const item of data.by_country){const row=node('div','member-bar');const track=node('div','member-bar-track');const fill=node('div','member-bar-fill');fill.style.width=`${Math.max(1,item.count/max*100)}%`;track.append(fill);row.append(node('span','',item.name),track,node('span','',item.count));chart.append(row);}
  const coverage=node('section','member-chart');coverage.append(node('h3','','采集与使用说明'),node('p','coverage-note',`日期基准：${data.as_of_date}（北京时间）`),node('p','coverage-note',`最近入库：${dateText(data.updated_at)}。后台按信源周期持续采集；本页刷新读取已入库结果。`),node('p','coverage-note','当前索引来源：世界银行。公告抓取不等于人工核验。投标资格、附件、更正与具体时区需在原始公告确认。'));
  $('member-charts').replaceChildren(chart,coverage);$('member-charts').hidden=true;$('member-stats').hidden=!['notices','deadlines'].includes(view);
}
function row(item){
  const card=node('article','member-row');const body=node('div');const meta=node('div','member-row-meta');for(const text of [item.country_name,item.category_name,item.funder,item.stage_name])meta.append(node('span','',text));
  const h=node('h3');h.append(button(item.title,()=>openNotice(item.id,item.snapshot_at||view==='follows'?item:null),'title-button'));body.append(meta,h,node('p','',`采购机构：${item.issuer||'见原公告'}`),node('p','',`公告编号：${item.reference||'见原公告'} · 发布 ${dateText(item.published_at)}`));
  if(item.follow)body.append(node('p','follow-stage',`跟进：${stages[item.follow.stage]}${item.follow.note?' · '+item.follow.note.slice(0,80):''}`));
  const right=node('div','member-row-right');const left=item.days_remaining;const text=item.snapshot_at?'收藏快照 · '+dateText(item.snapshot_at):item.status==='awarded'?'已授标':item.status==='closed'?'日期已过':left===0?'截止日期为今天':left!=null?`距截止日期 ${left} 天`:'截止日期待核实';
  right.append(node('span','',text),node('strong','',item.deadline||'采购预告 / 未明确'),button(item.follow?'查看跟进':'收藏线索',async()=>{
    if(item.follow){openNotice(item.id,item.snapshot_at||view==='follows'?item:null);return;}
    try{await api('/api/member/follows/'+item.id,{method:'PUT',body:JSON.stringify({stage:'saved',note:''})});load();}catch(err){$('member-message').textContent=err.message;}
  }));card.append(body,right);return card;
}
function noticeTable(items){
  const wrap=node('div','guard-table-scroll');wrap.tabIndex=0;wrap.setAttribute('role','region');wrap.setAttribute('aria-label','采购检索结果');
  const table=node('table','guard-data-table'),head=node('thead'),tr=node('tr');
  for(const label of ['公告 / 机构','国家 / 类别','阶段','截止日期','跟进']){const th=node('th','',label);th.scope='col';tr.append(th);}head.append(tr);
  const body=node('tbody');for(const item of items){const tr=node('tr'),title=node('td');title.append(button(item.title,()=>openNotice(item.id),'title-button'),node('p','coverage-note',item.issuer||'机构未披露'),node('p','coverage-note',item.reference||'编号未披露'));
    const market=node('td');market.append(node('span','',item.country_name),node('p','coverage-note',item.category_name));
    const due=node('td');due.append(node('span','',item.deadline||'待核实'),node('p','coverage-note',item.days_remaining==null?'请核对原公告时区':item.days_remaining<0?'日期已过':item.days_remaining===0?'日期为今天':`剩 ${item.days_remaining} 天`));
    const action=node('td');action.append(button(item.follow?'查看跟进':'核验与收藏',()=>openNotice(item.id)));
    tr.append(title,market,node('td','',item.stage_name),due,action);body.append(tr);
  }table.append(head,body);wrap.append(table);return wrap;
}
function resetPage(){offset=0;load();}
/* v3.2：四个一级入口（工作台／市场与情报／项目管理／研究与研判）＋个人工具区（我的关注／我的服务／账号与权益）。
   视图名与 hash 全部保留：#market、#notices、#deadlines、#updates、#preferences、#follows、#searches、
   #projects/{id}、#checks、#research、#services、#account、#overview 均继续可用；旧组名 #intelligence、#monitoring 作别名。 */
const groups={workspace:[['overview','我的更新']],market:[['market','市场动态'],['notices','采购检索'],['deadlines','截止日历'],['updates','采购更新']],following:[['preferences','关注方向'],['follows','采购收藏'],['searches','检索条件']],projects:[['projects','项目资料'],['checks','巡检记录']]};
const groupFor=name=>Object.keys(groups).find(k=>groups[k].some(([v])=>v===name))||name;
function changeView(next){
  const legacy={intelligence:'market',monitoring:'projects'};
  if(legacy[next]){changeView(legacy[next]);return;}
  if(groups[next]&&groups[next][0][0]!==next){changeView(groups[next][0][0]);return;}
  const [name,id]=next.split('/');const allowed=['overview','market','preferences','research','account','projects','checks','services','notices','deadlines','follows','searches','updates'];
  if(!allowed.includes(name)){changeView('overview');return;}
  if(!location.hash && next==='overview')history.replaceState(null,'','#overview');
  if(location.hash!=='#'+next){location.hash=next;return;}
  if ($('notice-dialog').open) $('notice-dialog').close();
  if(name!=='services')document.getElementById('service-dialog')?.close();
  if (name!=='services') {
    const url=new URL(location.href);
    for(const key of ['service','project_id','park_id','request_id','notice_id','topic','entry'])url.searchParams.delete(key);
    if(url.href!==location.href)history.replaceState({},'',url);
  }
  ++serial;view=name;offset=0;const group=groupFor(name);
  updateCursor=null;updateNext=null;updateHistory=[];
  for(const b of document.querySelectorAll('[data-group]')){b.classList.toggle('active',b.dataset.group===group);b.setAttribute('aria-current',b.dataset.group===group?'page':'false');}
  const current = document.querySelector('.customer-tabs .active');
  const title = titles[name] || current?.textContent || '我的首页';
  $('customer-title').textContent = title;
  document.title = title + ' · GUARD 客户中心';
  if(current)current.parentElement.scrollLeft = Math.max(0,current.offsetLeft-current.parentElement.offsetLeft-12);
  window.scrollTo({top:0,behavior:'instant'});
  const nav=$('workspace-subnav');nav.hidden=!groups[group]||groups[group].length<2;nav.replaceChildren();for(const [key,label]of groups[group]||[]){const b=button(label,()=>changeView(key));b.setAttribute('aria-current',key===name?'page':'false');nav.append(b);}
  for(const key of ['member-content','member-lock','service-desk','project-desk','workspace-home','monitoring-note'])$(key).hidden=true;
  if(!entitlement){
    showLock(name==='notices'?'登录后继续查看采购公告':name==='services'?'登录后继续办理服务':'登录客户中心',true);return;
  }
  if(['overview','market','preferences','research','account'].includes(view)){$('workspace-home').hidden=false;renderWorkspace($('workspace-home'),entitlement,{view,open:changeView});return;}
  if(['projects','checks'].includes(view)){$('monitoring-note').hidden=false;$('project-desk').hidden=false;renderProjectDesk($('project-desk'),entitlement,{view,id:view==='projects'&&/^\d+$/.test(id||'')?id:null,open:changeView});return;}
  if(view==='services'){$('service-desk').hidden=false;renderServices($('service-desk'),entitlement);return;}
  if(['notices','deadlines','updates'].includes(view)&&!entitlement.products.intelligence.active){showLock('采购检索与更新需要对应的情报权益');return;}
  $('member-content').hidden=false;$('member-view-title').textContent=titles[view];$('member-filters').hidden=['follows','searches','updates'].includes(view);$('member-charts').hidden=true;
  if(view==='deadlines'){filters.status.value='active';filters.due_days.value='90';}
  load();
  if (view==='notices' && /^(?:[a-f0-9]{32}|[1-9]\d{0,14})$/.test(id||'')) {
    history.replaceState({},'',location.pathname+location.search+'#notices');
    openNotice(id);
  }
}
window.addEventListener('hashchange',()=>{changeView(location.hash.slice(1)||'overview');});

async function load(){
  const request=++serial;$('member-message').textContent='正在读取…';$('member-results').setAttribute('aria-busy','true');$('member-prev').hidden=true;$('member-next').hidden=true;$('member-page').textContent='';
  try{
    if(view==='updates'){
      const data=await api('/api/member/procurement-updates'+(updateCursor?'?before_id='+updateCursor:''));if(request!==serial)return;
      rows=[];updateNext=data.next_before_id;$('member-stats').hidden=true;$('member-coverage').textContent=data.coverage;
      $('member-results').replaceChildren(...data.items.map(item=>updateCard(item,{openNotice,markRead:id=>api('/api/member/procurement-updates/'+id+'/read',{method:'PUT'})})));
      $('member-message').textContent=data.items.length?`${data.items.length} 条相关更新。已读状态仅自己可见。`:updateNext?'当前批次没有匹配更新，后面仍有记录，可继续下一页。':'当前没有匹配的更新。可先收藏公告或保存检索条件；系统从关注建立后开始匹配已入库变化。';
      $('member-prev').hidden=!updateHistory.length;$('member-next').hidden=!updateNext;return;
    }
    if(view==='searches'){
      const data=await api('/api/member/searches');if(request!==serial)return;$('member-stats').hidden=true;$('member-results').replaceChildren(...data.map(item=>{const r=node('article','search-entry');const d=node('div');d.append(node('h3','',item.name),node('p','',Object.entries(item.filters).filter(([,v])=>v!=null&&v!=='').map(([k,v])=>`${({q:'关键词',country:'国家',category:'类别',status:'阶段',due_days:'截止天数'})[k]}：${v}`).join(' · ')));const actions=node('div');actions.append(button('使用条件',()=>{for(const [key,input]of Object.entries(filters))input.value=item.filters[key]??(key==='status'?'active':'');changeView('notices');}),button('归档',async()=>{try{await api('/api/member/searches/'+item.id,{method:'DELETE'});load();}catch(err){$('member-message').textContent=err.message;}}));r.append(d,actions);return r;}));$('member-message').textContent=data.length?`${data.length} 组保存条件。点击即可重新检索最新入库公告。`:'还没有保存检索条件。先在公告检索中组合条件，再点击“保存条件”。';return;
    }
    const query=new URLSearchParams({...currentFilters(),limit:'20',offset:String(offset)});
    const data=view==='follows'?await api('/api/member/follows'):await api('/api/member/procurement?'+query);if(request!==serial)return;
    rows=data.items;if(view!=='follows'){lastData=data;metrics(data);setOptions(filters.country,data.countries,'全部国家');setOptions(filters.category,data.categories,'全部类别');$('member-coverage').textContent=data.coverage+' 剩余天数为日期差，不代表该日仍可提交。';}else{$('member-stats').hidden=true;$('member-coverage').textContent='跟进阶段与备注仅当前账号可见。暂不跟进的记录可在详情中重新调整。';}
    const container=$('member-results');container.replaceChildren();
    if(view==='deadlines'){
      let date='';for(const item of rows){if(item.deadline!==date){date=item.deadline;container.append(node('h3','calendar-date',date||'日期待核实'));}container.append(row(item));}
    }else if(view==='notices'&&rows.length)container.append(noticeTable(rows));else container.append(...rows.map(row));
    $('member-message').textContent=rows.length?`${view==='follows'?rows.length:data.total} 条${view==='follows'?'个人跟进':'匹配公告'}`:'没有符合条件的记录。可调整筛选或收藏其他线索。';
    if(view!=='follows'){$('member-prev').hidden=!offset;$('member-next').hidden=offset+20>=data.total;$('member-page').textContent=data.total?`${offset+1}–${Math.min(offset+20,data.total)} / ${data.total}`:'';}
  }catch(err){if(request!==serial)return;$('member-results').replaceChildren();$('member-message').textContent=err.message;if(err.status===401||err.status===403){$('member-content').hidden=true;showLock(err.status===401?'请先登录客户账号':'会员未开通或已到期',err.status===401);}}
  finally{if(request===serial)$('member-results').setAttribute('aria-busy','false');}
}
function showLock(title,login=false){const box=$('member-lock');box.hidden=false;const text=node('div');text.append(node('h3','',title),node('p','','情报、项目监测和研究按各自范围开通。普通账号仍可维护自己的关注、项目资料和服务记录；是否购买由你决定。'));const actions=node('div');actions.append(link('查看服务范围','/services',false,'quiet-button'));
  if(login)actions.append(link('登录 / 申请账号 →','/login?next='+encodeURIComponent(location.pathname+location.search+location.hash),false,'button'));
  else {
    actions.append(link('咨询情报订阅 →','/member?service=procurement#services',false,'button'),link('查看公开精选','/procurement',false,'quiet-button'));
    if(entitlement?.request_pending)text.append(node('p','','此前的开通申请已收到，无需重复提交。'));actions.append(button('查看我的服务与开通进度',()=>changeView('services'),'button'));}
  box.replaceChildren(text,actions);}

function ics(item){const raw=(item.deadline||'').replaceAll('-','');if(!/^\d{8}$/.test(raw))return;const d=new Date(item.deadline+'T00:00:00Z');d.setUTCDate(d.getUTCDate()+1);const end=d.toISOString().slice(0,10).replaceAll('-','');const esc=t=>String(t).replaceAll('\\','\\\\').replaceAll('\n','\\n').replaceAll(',','\\,').replaceAll(';','\\;');download('guard-deadline-'+item.id+'.ics',['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//GUARD//Deadline Calendar//ZH','BEGIN:VEVENT',`UID:guard-procurement-${item.id}@guard`,`DTSTAMP:${new Date().toISOString().replace(/[-:]/g,'').replace(/\.\d{3}/,'')}`,`DTSTART;VALUE=DATE:${raw}`,`DTEND;VALUE=DATE:${end}`,`SUMMARY:${esc(item.title)}`,`DESCRIPTION:${esc('仅为公告日期提醒，请核对原始公告的具体时刻和时区。\n'+item.url)}`,'END:VEVENT','END:VCALENDAR'].join('\r\n'),'text/calendar;charset=utf-8');}
let noticeSeq=0;
async function openNotice(id,savedItem=null){
  const seq=++noticeSeq;
  const dialog=$('notice-dialog');$('notice-detail').textContent='正在读取公告详情…';if(!dialog.open)dialog.showModal();
  try{
    const item=savedItem?{...savedItem,body:'',verification:'这是收藏时保存的公告信息。最新公告、更正和期限请核对官方原文。',checklist:[]}:await api('/api/member/'+(String(id).length===32?'preview/':'procurement/')+id);
    if(seq!==noticeSeq||!dialog.open)return;
    id=item.id;
    const root=$('notice-detail');root.replaceChildren(node('h2','',item.title));
    const facts=node('dl','notice-facts');for(const [key,value]of [['国家',item.country_name],['类别',item.category_name],['资金方',item.funder],['公告阶段',item.stage_name],['采购机构',item.issuer],['公告编号',item.reference],['截止日期',item.deadline||'未提供'],['发布时间',dateText(item.published_at)],['采集日期',dateText(item.fetched_at)]])facts.append(node('dt','',key),node('dd','',value||'未提供'));
    root.append(facts,node('p','',item.verification),link('打开官方原始公告 ↗',item.url,true,'button'));if(entitlement?.products.intelligence.active){root.append(button('加入项目 →',()=>{dialog.close();assignNotice(id);},'quiet-button'));
      if(!entitlement.staff)root.append(button('委托专题研判 →',()=>{dialog.close();const u=new URL('/member',location.origin);u.searchParams.set('service','research');u.searchParams.set('notice_id',String(id));u.hash='services';history.replaceState({},'',u);changeView('services');},'quiet-button'));}
    if(item.deadline)root.append(button('保存截止日期到日历',()=>ics(item)));
    const checklist=node('ul');for(const line of item.checklist)checklist.append(node('li','',line));if(item.checklist.length)root.append(node('h3','','参与前核对'),checklist);if(item.body)root.append(node('div','notice-body',item.body));
    const form=node('form');const stageLabel=node('label','','个人跟进阶段');const select=node('select');for(const [value,label]of Object.entries(stages))select.append(new Option(label,value));select.value=item.follow?.stage||'saved';stageLabel.append(select);const noteLabel=node('label','','个人备注（仅自己可见）');const note=node('textarea');note.maxLength=3000;note.value=item.follow?.note||'';noteLabel.append(note);const save=node('button','button','保存跟进');save.type='submit';const status=node('p');status.setAttribute('role','status');form.append(stageLabel,noteLabel,save,status);root.append(form);
    form.addEventListener('submit',async event=>{event.preventDefault();save.disabled=true;try{await api('/api/member/follows/'+id,{method:'PUT',body:JSON.stringify({stage:select.value,note:note.value})});status.textContent='跟进已保存。';load();}catch(err){status.textContent=err.message;}finally{save.disabled=false;}});
  }catch(err){
    if(seq!==noticeSeq||!dialog.open)return;
    const box=$('notice-detail');
    box.replaceChildren(node('h2','','未能打开这条公告'),node('p','',err.message));
    if(err.status===403)box.append(link('查看账号与权益','/member#account',false,'button'));
    box.append(button('返回公告检索',()=>dialog.close()));
  }
}
$('member-signout').addEventListener('click',async()=>{try{await api('/api/auth/logout',{method:'POST'});location.href='/about';}catch(err){$('member-account').textContent=err.message;}});
$('notice-close').addEventListener('click',()=>$('notice-dialog').close());$('search-close').addEventListener('click',()=>$('search-dialog').close());

$('member-filters').addEventListener('submit',e=>{e.preventDefault();resetPage();});for(const input of [filters.country,filters.category,filters.status,filters.due_days])input.addEventListener('change',resetPage);
$('member-reset').addEventListener('click',()=>{$('member-filters').reset();resetPage();});$('member-refresh').addEventListener('click',()=>{if(view==='updates'){updateCursor=null;updateHistory=[];}load();});$('member-prev').addEventListener('click',()=>{if(view==='updates')updateCursor=updateHistory.pop()??null;else offset=Math.max(0,offset-20);load();});$('member-next').addEventListener('click',()=>{if(view==='updates'){if(!updateNext)return;updateHistory.push(updateCursor);updateCursor=updateNext;}else offset+=20;load();});
$('member-save-search').addEventListener('click',()=>{$('search-save-error').textContent='';$('search-dialog').showModal();});
$('search-save-form').addEventListener('submit',async e=>{e.preventDefault();e.submitter.disabled=true;try{await api('/api/member/searches',{method:'POST',body:JSON.stringify({name:$('search-name').value.trim(),filters:currentFilters()})});$('search-dialog').close();$('member-message').textContent='检索条件已保存，可在“保存的条件”中使用。';}catch(err){$('search-save-error').textContent=err.message;}finally{e.submitter.disabled=false;}});
$('member-export').addEventListener('click',()=>{if(!rows.length)return;const quote=value=>'"'+String(value??'').replace(/^[=+\-@\t\r]/,"'$&").replaceAll('"','""')+'"';const fields=['title','country_name','category_name','stage_name','issuer','reference','deadline','url'];const csv=[['标题','国家','类别','阶段','机构','编号','截止日期','官方原文'].map(quote).join(','),...rows.map(item=>fields.map(key=>quote(item[key])).join(','))].join('\r\n');download('guard-procurement-page.csv','\ufeff'+csv,'text/csv;charset=utf-8');});
try{
  const access=await api('/api/member/access');
  entitlement=access;
  $('member-signout').hidden=false;
  $('member-account').textContent=access.display_name || '账号';
  $('internal-workspace').hidden=!access.staff;
  if(access.staff){
    $('member-entitlement').hidden=false;
    $('member-entitlement').textContent='团队账号正在查看客户界面。这里仅显示本账号的个人记录。';
  }
  $('monitoring-note').querySelector('a').hidden=access.staff;
  changeView(location.hash.slice(1)||'overview');
}catch(err){
  if(err.status===401)location.replace('/login?next='+encodeURIComponent(location.pathname+location.search+location.hash));
  else showLock('暂时无法读取账号状态',true);
}
