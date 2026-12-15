import {node,link,api,dateText} from './product-core.js';
const names={procurement:'情报订阅咨询',monitoring:'项目监测评估',research:'专题研究委托',project_support:'项目研判委托'};
function field(label,tag,name,max,required=false){const wrap=node('label','',label),input=node(tag);input.name=name;input.maxLength=max;input.required=required;wrap.append(input);return wrap;}
function action(text,fn){const b=node('button','quiet-button',text);b.type='button';b.addEventListener('click',fn);return b;}
export async function renderServices(root,access){
  const token=String(Number(root.dataset.request||0)+1);
  root.dataset.request=token;
  const current=()=>root.dataset.request===token&&!root.hidden;
  root.replaceChildren(node('h2','','我的服务'),node('p','coverage-note','这里记录需求、方案报价、客户确认与交付进度。账号可持续查看自己的服务记录。报价、付款和具体产品权益分别处理，以确认的方案和账号权益为准。'));
  if(access.staff){root.append(['admin','operator'].includes(access.role)?link('前往客户服务运营 →','/team#/client-services',false,'button'):node('p','coverage-note','客户服务由运营团队处理。'));return;}
  const message=node('p','coverage-note'),list=node('div'),newBox=node('details','service-new'),summary=node('summary','','提交新需求');newBox.append(summary);
  const form=node('form','service-form'),choice=node('label','','服务类型'),select=node('select');select.name='service';for(const [key,name]of Object.entries(names))select.append(new Option(name,key));const requestedType=new URLSearchParams(location.search).get('service');select.value=Object.hasOwn(names,requestedType)?requestedType:'research';choice.append(select);
  form.append(choice,field('需求名称','input','title',160,true),field('关注国家 / 地区','input','country',100),field('所属行业','input','industry',100),field('希望解决什么问题、希望何时完成','textarea','brief',3000,true));
  const submit=node('button','button','提交需求'),status=node('p');status.setAttribute('role','status');submit.type='submit';submit.disabled=true;form.append(submit,status);newBox.append(form);root.append(message,list,newBox);
  let data;
  try{data=await api('/api/member/services');}catch(err){message.textContent=err.message;return;}
  if(!current())return;
  message.textContent=data.items.length?`${data.items.length} 条服务记录。点击查看方案、补充需求或阅读运营回复。`:'还没有服务记录。提交一次需求后，可在这里跟踪后续处理。';
  const params=new URLSearchParams(location.search);if(!data.items.length||params.has('service'))newBox.open=true;
  const projectId=params.get('project_id'),parkId=params.get('park_id'),noticeId=params.get('notice_id');let linkedProject=null,linkedNoticeId=null,linkedParkId=null;
  if(/^\d+$/.test(projectId||'')){try{linkedProject=await api('/api/member/projects/'+projectId);form.elements.title.value=('项目研判：'+linkedProject.name).slice(0,160);form.elements.country.value=linkedProject.country_name;form.elements.industry.value=linkedProject.industry_name;form.elements.brief.value='关联项目：'+linkedProject.name+'\n业务阶段：'+linkedProject.stage_name+'\n希望核对的问题：';newBox.open=true;}catch(err){status.textContent=err.message;}}
  else if(parkId){try{const park=await api('/api/public/parks/'+encodeURIComponent(parkId));linkedParkId=park.id;const context=node('div','workspace-note');context.append(node('p','','本次需求关联候选园区：'),link(park.name,'/parks/'+encodeURIComponent(park.id)),node('p','coverage-note','提交后保留当时的公开资料快照；以下需求文字可以自行修改。'),action('取消园区关联',()=>{linkedParkId=null;context.remove();}));form.prepend(context);form.elements.service.value='research';form.elements.title.value=('园区选址研究：'+park.name).slice(0,160);form.elements.country.value=park.country_zh||'';form.elements.industry.value=(park.sector_tags||[]).slice(0,2).join(' / ');form.elements.brief.value=`候选园区：${park.name}（${park.country_zh} · ${park.location_text}）\n公开状态：${park.status_summary}\n企业用途与待核实条件（用地/厂房、供电容量、预算与计划交付时间）：`;newBox.open=true;}catch(err){status.textContent=err.message;}}
  else if(/^\d+$/.test(noticeId||'')){try{const item=await api('/api/member/procurement/'+noticeId);linkedNoticeId=item.id;form.elements.service.value='research';form.elements.title.value=('采购公告研判：'+item.title).slice(0,160);form.elements.country.value=item.country_name||'';form.elements.industry.value=item.category_name||'';form.elements.brief.value=`关联采购公告：${item.title}\n公告编号：${item.reference||'见原公告'} · 截止日期：${item.deadline||'待核实'}\n希望核对的资格条件、标书要求或属地执行问题：`;newBox.open=true;}catch(err){status.textContent=err.message;}}
  if(!current())return;
  const entry=params.get('entry'),topic=params.get('topic');
  if (!projectId && !parkId && !noticeId && entry) {
    try {
      const item=await api('/api/public/content/'+encodeURIComponent(entry));
      if(!current())return;
      if(!['investment','risk'].includes(item.kind))throw new Error();
      form.elements.service.value=item.kind==='risk'?'monitoring':'research';
      form.elements.title.value=(item.kind_name+' · '+item.title).slice(0,160);
      form.elements.country.value=item.country_name;
      form.elements.industry.value=item.industry||'';
      form.elements.brief.value='参考资料：'+item.title+'\n'+location.origin+'/library/'+encodeURIComponent(item.slug)+'\n希望核对的问题：';
      newBox.open=true;
    }catch{
      status.textContent='参考资料已不可用。';
      form.append(link('重新填写需求','/member#services',false,'text-link'));
      return;
    }
  } else if (!projectId && !parkId && !noticeId && topic && topic.length<=30) {
    form.elements.title.value=topic+'咨询';
    form.elements.brief.value='咨询方向：'+topic+'\n具体问题：';
  }
  const hasContext=!!(projectId||noticeId||parkId);
  if(hasContext && !linkedProject && !linkedParkId && !linkedNoticeId){
    status.textContent=status.textContent||'关联资料不可用，未提交需求。';
    form.append(link('取消关联并重新填写','/member#services',false,'text-link'));
  }else submit.disabled=false;
  if(linkedProject||linkedNoticeId){
    const info=node('div','workspace-note');
    info.append(node('p','',linkedProject?'已关联个人项目 · '+linkedProject.name:'已关联采购公告 · '+form.elements.title.value.replace(/^采购公告研判：/,'')),
      node('p','coverage-note','运营可查看你在本表中提交的内容。个人跟进备注和项目台账不会自动共享。'),
      action('取消关联',()=>{linkedNoticeId=null;linkedProject=null;info.remove();}));
    form.prepend(info);
  }
  for(const item of data.items){const card=node('article','service-card'),top=node('div','service-card-top');top.append(node('span','tag',item.service_name),node('span','service-state',item.status_name));card.append(top,node('h3','',item.title),node('p','service-next',item.next_action),node('p','',`${[item.country,item.industry].filter(Boolean).join(' · ')||'待沟通具体需求'} · 更新 ${dateText(item.updated_at)}`),action('查看进度与沟通 →',()=>openDetail(item.id,()=>renderServices(root,access))));list.append(card);}
  const requested=params.get('request_id');if(/^\d+$/.test(requested||'')){const url=new URL(location.href);url.searchParams.delete('request_id');history.replaceState({},'',url);openDetail(Number(requested),()=>renderServices(root,access));}
  form.addEventListener('submit',async e=>{e.preventDefault();submit.disabled=true;try{const body=Object.fromEntries(new FormData(form));if(linkedProject)body.project_id=linkedProject.id;if(linkedNoticeId)body.notice_id=linkedNoticeId;if(linkedParkId)body.park_id=linkedParkId;const created=await api('/api/member/services',{method:'POST',body:JSON.stringify(body)});if(!current())return;const next=new URL(location.href);for(const key of ['service','park_id','notice_id','project_id'])next.searchParams.delete(key);next.searchParams.set('request_id',String(created.id));next.hash='services';history.replaceState({},'',next);await renderServices(root,access);}catch(err){status.textContent=err.message;submit.disabled=false;}});
}
async function openDetail(id,refresh){
  document.getElementById('service-dialog')?.remove();const dialog=node('dialog','notice-dialog');dialog.id='service-dialog';const top=node('div','dialog-top'),close=action('关闭 ×',()=>dialog.close()),body=node('div');top.append(node('span','','SERVICE RECORD'),close);dialog.append(top,body);document.body.append(dialog);dialog.addEventListener('close',()=>{dialog.remove();if(location.hash==='#services')refresh();},{once:true});dialog.showModal();
  async function load(){body.textContent='正在读取服务记录…';try{const item=await api('/api/member/services/'+id);body.replaceChildren(node('h2','',item.title),node('p','service-state',`${item.service_name} · ${item.status_name}`),node('p','service-copy',item.brief));
    body.append(node('p','service-next',item.next_action));
    if(item.project_id)body.append(link('查看关联项目 →','/member#projects/'+item.project_id,false,'project-service-link'));
    if(item.notice_id)body.append(link('核对关联公告 →','/member#notices/'+item.notice_id,false,'project-service-link'));
    if(item.park){const p=item.park.snapshot;body.append(node('h3','','关联候选园区'),link(p.name,'/parks/'+encodeURIComponent(item.park.park_id)),node('p','coverage-note',`${p.country_zh} · 提交时资料整理日期：${p.reviewed_at||'未提供'}。此处保留提交时的公开资料，最新条件请另行核实。`));}
    if(item.scope){const quote=node('section','service-quote');quote.append(node('h3','','服务方案'),node('p','',`报价：人民币 ${item.quote_cny??'待确认'} 元 · 交付日期：${item.due_date||'待确认'}`),node('p','service-copy',item.scope),node('p','coverage-note','报价确认不代表已付款或自动开通产品权益；付款方式与凭证由运营另行确认。'));body.append(quote);
      if(item.can_confirm){const confirm=action('确认上述报价、范围与交付日期',async()=>{confirm.disabled=true;try{await api('/api/member/services/'+id+'/confirm',{method:'POST',body:JSON.stringify({revision:item.revision})});load();}catch(err){error.textContent=err.message;confirm.disabled=false;}}),error=node('p');error.setAttribute('role','alert');quote.append(confirm,error);}
    }
    body.append(node('h3','','沟通与交付记录'));for(const m of item.messages){const entry=node('article','service-message');entry.append(node('p','coverage-note',`${({customer:'你',team:'GUARD 运营',system:'流程记录'})[m.role]} · ${dateText(m.created_at)}`),node('p','service-copy',m.body));body.append(entry);}if(!item.messages.length)body.append(node('p','coverage-note','需求已登记，等待运营接手。'));
    if(item.status!=='closed'){const form=node('form'),input=field('补充需求 / 回复运营','textarea','body',3000,true),submit=node('button','button','发送补充'),status=node('p');status.setAttribute('role','status');submit.type='submit';form.append(input,submit,status);body.append(form);form.addEventListener('submit',async e=>{e.preventDefault();submit.disabled=true;try{await api('/api/member/services/'+id+'/messages',{method:'POST',body:JSON.stringify({revision:item.revision,body:form.elements.body.value})});load();}catch(err){status.textContent=err.message;submit.disabled=false;}});}
  }catch(err){body.textContent=err.message;}}
  dialog.addEventListener('click',event=>{if(event.target.closest('a[href^="/member"],a[href*="#projects/"],a[href*="#notices/"]'))dialog.close();});
  load();
}
