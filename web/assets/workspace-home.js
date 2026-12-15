import {node,link,api,dateText,contentCard} from './product-core.js';
const action=(text,fn,cls='quiet-button')=>{const b=node('button',cls,text);b.type='button';b.addEventListener('click',fn);return b;};
function heading(root,title,copy){root.append(node('h2','workspace-title',title),node('p','coverage-note',copy));}
function newsCard(item){const c=node('article','workspace-feed-item');c.append(link(item.title,item.url,true,'text-link'),node('p','coverage-note',`${item.country_name} · ${item.source} · ${dateText(item.published_at||item.fetched_at)}`));return c;}
export async function renderWorkspace(root,access,{view,open}){
 const token=String(Number(root.dataset.request||0)+1);root.dataset.request=token;root.replaceChildren(node('p','coverage-note','正在读取…'));
 try{
  if(view==='preferences'){const d=await api('/api/member/preferences');if(root.dataset.request!==token)return;root.replaceChildren();heading(root,'关注与订阅','关注国家和行业，保存自己的方向。市场动态目前按关注国家展示，情报检索仍按已开通范围访问。');
   const form=node('form','service-form'),groups=node('div','workspace-interest-grid');for(const [key,label,options]of [['countries','关注国家',d.country_options],['industries','关注行业',d.industry_options]]){const field=node('fieldset','workspace-checkboxes');field.append(node('legend','',label));for(const option of options){const label=node('label'),input=node('input');input.type='checkbox';input.name=key;input.value=option.code;input.checked=d[key].includes(option.code);label.append(input,node('span','',option.name));field.append(label);}groups.append(field);}const submit=node('button','button','保存关注'),status=node('p');status.setAttribute('role','status');submit.type='submit';form.append(groups,submit,status);root.append(form,node('p','coverage-note','关注与保存条件可在站内使用。邮件或短信推送需另行开通，不会自动订阅。'));form.addEventListener('submit',async e=>{e.preventDefault();submit.disabled=true;try{const body={};for(const key of ['countries','industries'])body[key]=[...form.querySelectorAll(`input[name="${key}"]:checked`)].map(x=>x.value);await api('/api/member/preferences',{method:'PUT',body:JSON.stringify(body)});status.textContent='关注已保存，概览将按关注国家展示公开动态。';}catch(err){status.textContent=err.message;}finally{submit.disabled=false;}});return;
  }
  if(view==='research'){const data=await api('/api/member/research');if(root.dataset.request!==token)return;root.replaceChildren();heading(root,'研究资料','国别、行业与办事资料可以独立阅读。外部参考、原创与授权范围分别标明。');const grid=node('div','directory-grid');for(const item of data.items){const c=contentCard(item);c.append(node('p','coverage-note',item.locked?'摘要可读，全文需要对应研究授权':'公开或已授权资料'));grid.append(c);}root.append(grid,link('提出独立研究需求 →','/member?service=research#services',false,'text-link'));if(!data.items.length)root.append(node('p','coverage-note','当前尚无已发布资料。可提出具体研究问题。'));return;}
  if(view==='account'){const current=await api('/api/member/access');if(root.dataset.request!==token)return;root.replaceChildren();heading(root,'账号与权益',`${current.display_name} · ${current.staff?'内部团队账号':'客户账号'}。账号用于保存个人资料，产品范围与有效期分别列明。`);const grid=node('div','directory-grid');for(const [key,state]of Object.entries(current.products)){const card=node('article','directory-card');card.append(node('span','label',state.source==='staff'?'团队访问':state.source==='legacy'?'原会员兼容':state.active?'独立产品权益':'未开通'),node('h3','',state.name),node('p','',state.expires_at?'有效至 '+dateText(state.expires_at):state.source==='staff'?'按团队权限访问':'可按需要咨询服务'));const scope=state.scope||{};const text=key==='intelligence'?[scope.countries?.length?'国家：'+scope.countries.join('、'):'当前索引覆盖国家',scope.categories?.length?'采购类别：'+scope.categories.join('、'):'当前采购类别'].join(' · '):key==='research'?(scope.entry_ids?.length?'资料编号：'+scope.entry_ids.join('、'):'按当前公开与授权资料范围'):scope.project_ids?.length?'评估涉及项目：'+scope.project_ids.join('、'):'项目资料可登记；持续监测需另行确认';if(state.active)card.append(node('p','',text));if(key==='monitoring')card.append(node('p','coverage-note','当前可维护项目资料与自录巡检；正式监测与核验结论交付按确认的方案办理。'));grid.append(card);}root.append(grid);if(current.legacy?.active)root.append(node('p','workspace-note','原会员期限和访问能力继续兼容保留，独立产品授权不会自动缩减原权益。'));root.append(link('查看服务范围 →','/services',false,'text-link'),node('p','coverage-note','报价确认、付款与权益开通分别处理。已有私人记录和服务记录仍可登录回顾。'));return;}
  const data=await api('/api/member/overview');if(root.dataset.request!==token)return;root.replaceChildren();
  if(view==='market'){heading(root,'市场动态',data.news_filtered?'按关注国家展示近期公开动态，保留来源与日期。':'近期公开动态。可以设置关注国家，再按业务方向阅读。');for(const item of data.news)root.append(newsCard(item));if(!data.news.length)root.append(node('p','coverage-note','当前关注国家暂无近期公开条目，可调整关注或浏览公开首页。'));root.append(action('调整关注国家 →',()=>open('preferences')));return;}
  renderCustomerHome(root, data);
 }catch(err){if(root.dataset.request===token)root.replaceChildren(node('p','coverage-note',err.message),action('重新加载',()=>renderWorkspace(root,access,{view,open})));}
}

function homePanel(title,href,label){
  const box=node('section','customer-panel'),top=node('div','customer-panel-head');
  top.append(node('h3','',title),link(label+' →',href));
  box.append(top);
  return box;
}

function homeRow(box,title,meta,href,badge=''){
  const row=link('',href,false,'customer-row');
  const body=node('div');
  body.append(node('strong','',title),node('small','',meta));
  row.append(body,node('span',badge?'customer-badge':'',badge||'→'));
  box.append(row);
}
function renderCustomerHome(root,data){
  const day=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date(data.as_of));
  const title=node('div','customer-intro');
  const caption=node('div');
  caption.append(node('p','eyebrow',day+'  /  北京时间'),node('h2','','我的首页'));
  const quick=node('div','customer-actions');
  quick.append(link('设置关注','#preferences'),link('查看项目','#projects'),
    data.products.intelligence.active ? link('检索采购 →','#notices',false,'button') : link('浏览公开采购 →','/procurement',false,'button'));
  title.append(caption,quick);
  root.append(title);
  const counts=node('nav','customer-counts');
  counts.setAttribute('aria-label','我的记录');
  for(const [name,value,href] of [['在管项目',data.counts.projects,'#projects'],['采购收藏',data.counts.saved_notices,'#follows'],['保存的检索',data.counts.searches,'#searches'],['未关闭服务',data.counts.services,'#services']]){
    const a=link('',href);a.append(node('span','',name),node('strong','',String(value)));counts.append(a);
  }
  root.append(counts);
  const grid=node('div','customer-grid');
  const todo=homePanel('需要我处理','#checks','巡检记录');
  const serviceUrl=item=>'/member?request_id='+item.id+'#services';
  const quotes=data.services.filter(x=>x.status==='quoted');
  for(const q of quotes)homeRow(todo,q.title,'服务方案 · '+q.next_action,serviceUrl(q),'查看方案');
  for(const task of data.tasks||[]){
    const due=task.due_date;
    const tag=!due?'未定日期':due<day?'已逾期':due===day?'今天到期':due;
    homeRow(todo,task.title,[task.project_name,task.action,due&&due<=day?due:null].filter(Boolean).join(' · '),'#projects/'+task.project_id,tag);
  }
  if(!quotes.length&&!data.tasks?.length){
    todo.append(node('p','coverage-note','暂无待确认方案或项目行动。'));
    if (!data.counts.countries) homeRow(todo,'设置关注国家','选择市场后，在首页查看相关动态与采购。','#preferences');
    if (!data.counts.projects) homeRow(todo,'登记项目与下一步行动','保存项目资料，记录巡检和截止日。','#projects');
  }
  const services=homePanel('服务进度','#services','全部服务');
  for(const item of data.services.filter(x=>x.status!=='quoted'))homeRow(services,item.title,item.next_action,serviceUrl(item),item.status_name);
  if(services.childElementCount===1)services.append(node('p','coverage-note',quotes.length?'待确认方案已列在“需要我处理”中。':'暂无服务记录。可以就市场调研、采购订阅或项目监测提交需求。'));
  services.append(link('查看服务与订阅 →','/services',false,'text-link'));
  if(!data.services.length && data.products.research.source!=='staff'){
    homeRow(services,'提交研究需求','说明关注的市场和需要解答的问题','/member?service=research#services');
  }
  const market=homePanel(data.news_filtered?'关注市场动态':'近期市场动态','#market','查看更多');
  for(const item of data.news.slice(0,4))market.append(newsCard(item));
  if(!data.news.length)market.append(node('p','coverage-note','暂无相关动态。'),link('浏览全部公开资讯 →','/#news'));
  const procurement=homePanel('采购线索',data.products.intelligence.active?'#notices':'/procurement',data.products.intelligence.active?'全部检索':'公开精选');
  for(const item of data.notices)homeRow(procurement,item.title,item.country_name+' · '+item.category_name+' · 截止 '+(item.deadline||'待核实'),'#notices/'+item.id);
  if(!data.notices.length)procurement.append(node('p','coverage-note',data.products.intelligence.active?'当前关注范围内暂无匹配线索。':'可免费浏览精选公告，完整检索按订阅范围开放。'));
  procurement.append(data.products.intelligence.active?link('查看采购更新 →','#updates',false,'text-link'):link('了解情报订阅 →','/services',false,'text-link'));
  grid.append(todo,services,market,procurement);
  root.append(grid);
}
