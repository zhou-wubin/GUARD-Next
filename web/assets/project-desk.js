import {node,link,api,dateText,download} from './product-core.js';
const kinds={site:'项目地点',route:'运输路线',provider:'服务商 / 供应商',contract:'合同对手方',port:'港口',power:'电力设施',other:'其他依赖'};
const projectStages={investigating:'前期考察',bidding:'投标准备',contracting:'签约筹备',construction:'建设实施',operating:'运营维护',archived:'已归档'};
let projectLayout='board';
let metaPromise;
const meta=()=>metaPromise||=(api('/api/member/projects/meta').catch(e=>{metaPromise=null;throw e;}));
function btn(text,fn,cls='quiet-button'){const b=node('button',cls,text);b.type='button';b.addEventListener('click',fn);return b;}
function field(label,name,value='',tag='input',max=300,required=false){const wrap=node('label','',label),input=node(tag);input.name=name;input.value=value??'';input.maxLength=max;input.required=required;wrap.append(input);return wrap;}
function selectField(label,name,options,value){const wrap=node('label','',label),select=node('select');select.name=name;for(const [key,text]of options)select.append(new Option(text,key));select.value=value??select.options[0]?.value;wrap.append(select);return wrap;}
function heading(root,title,description,actions=[]){const row=node('div','section-heading'),copy=node('div');copy.append(node('p','eyebrow','GUARD / PROJECT DESK'),node('h2','',title));row.append(copy,...actions);root.append(row,node('p','coverage-note',description));}
function dialog(title){const old=document.getElementById('project-dialog');old?.close();old?.remove();const d=node('dialog','notice-dialog');d.id='project-dialog';const bar=node('div','dialog-top');bar.append(node('span','','PROJECT RECORD'),btn('关闭 ×',()=>d.close()));d.append(bar,node('h2','',title));document.body.append(d);d.addEventListener('close',()=>d.remove(),{once:true});d.showModal();return d;}
function card(project,open){const c=node('article','directory-card project-tile'),tags=node('div','tag-row');tags.append(node('span','tag',project.country_name),node('span','tag',project.stage_name));c.append(tags,node('h3','',project.name),node('p','',`${project.industry_name} · ${project.location||'位置待补充'}`),node('p','',`${project.notice_count} 条关联采购 · ${project.open_checks} 项未完成巡检`),btn('进入项目 →',()=>open('projects/'+project.id),'text-link'));return c;}
function checkCard(item,open){const c=node('article','service-card'),top=node('div','service-card-top');top.append(node('span','service-state',item.status_name),node('span','',item.due_date?'计划日期 '+item.due_date:'计划日期未设置'));c.append(top,node('h3','',item.title),node('p','service-copy',item.observation||'尚未填写观察记录'),node('p','service-copy',item.action?'下一步 / 处理结果：'+item.action:'下一步行动待填写'));if(item.dependency)c.append(node('p','',`涉及依赖：${item.dependency}`));if(item.project_name)c.append(btn('打开项目 · '+item.project_name,()=>open('projects/'+item.project_id)));return c;}
export async function renderProjectDesk(root,access,{view='overview',id=null,open}){
  const token=String(Number(root.dataset.request||0)+1);root.dataset.request=token;root.replaceChildren(node('p','coverage-note','正在读取项目工作台…'));
  try{
    if(id){const data=await api('/api/member/projects/'+id);if(root.dataset.request!==token)return;renderDetail(root,data,open,access);return;}
    const data=await api('/api/member/projects');if(root.dataset.request!==token)return;root.replaceChildren();
    const title=view==='checks'?'巡检记录':view==='projects'?'项目资料':'工作台概览';
    const description=view==='checks'?'围绕地点、运输、供应商和合同记录变化、核对证据与下一步行动。自录事项不等于已核实的项目影响。':view==='projects'?'从考察、投标准备到建设运营，把采购线索、关键依赖、巡检行动和研究需求放回同一个项目。':'以自己的项目为中心，查看待核对事项、采购线索与服务进度。采购是项目入口，巡检贯穿后续跟进。';
    heading(root,title,description,data.can_edit?[btn('登记项目 ＋',()=>projectForm({},p=>open('projects/'+p.id)),'button button-small')]:[]);
    if(!data.can_edit)root.append(node('p','workspace-note','你可以查看已有项目和保存的公告快照。新增或编辑项目、关联新公告需开通对应情报权益。'));
    if(view==='overview'){
      const stats=node('div','member-kpis');for(const [name,value]of [['在管项目',data.stats.projects],['待处理巡检',data.stats.open_checks],['已逾计划日期',data.stats.overdue_checks],['关联采购线索',data.stats.linked_notices]]){const item=node('article');item.append(node('span','',name),node('strong','',value));stats.append(item);}root.append(stats);
      const quick=node('div','workspace-quick');quick.append(btn('我的项目 →',()=>open('projects')),btn('项目巡检 →',()=>open('checks')),btn('采购检索 →',()=>open('notices')),btn('我的服务 →',()=>open('services')));root.append(quick);
    }
    if(view!=='checks'){
      if(view==='overview')root.append(node('h3','workspace-section-title','最近项目'));
      const grid=node('div',view==='projects'&&projectLayout==='board'?'guard-project-board':'directory-grid');
      if(view==='projects'){
        const controls=node('div','workspace-quick');controls.setAttribute('role','group');controls.setAttribute('aria-label','项目视图');
        for(const [layout,label]of [['board','阶段看板'],['list','项目列表']]){const b=btn(label,()=>{projectLayout=layout;renderProjectDesk(root,access,{view,open});});b.setAttribute('aria-pressed',String(projectLayout===layout));controls.append(b);}root.append(controls);
      }
      if(view==='projects'&&projectLayout==='board'){
        for(const [stage,label]of Object.entries(projectStages)){const projects=data.items.filter(p=>p.stage===stage),col=node('section','guard-project-column');col.append(node('h3','',`${label} · ${projects.length}`));for(const p of projects)col.append(card(p,open));if(!projects.length)col.append(node('p','coverage-note','暂无项目'));grid.append(col);}
      }else for(const p of view==='overview'?data.items.slice(0,3):data.items)grid.append(card(p,open));root.append(grid);
      if(!data.items.length){const empty=node('section','workspace-empty');empty.append(node('h3','','从一个真实项目开始'),node('p','','先登记项目所在国家、业务阶段和关键依赖，再把采购公告加入项目，持续记录核对与行动。'));if(data.can_edit)empty.append(btn('登记第一个项目',()=>projectForm({},p=>open('projects/'+p.id)),'button'));else empty.append(link('了解服务范围 →','/services',false,'button'));root.append(empty);}
    }
    if(view!=='projects'){
      root.append(node('h3','workspace-section-title',view==='checks'?'待核对与持续跟踪':'接下来要处理'));
      for(const c of data.checks.slice(0,view==='overview'?5:50))root.append(checkCard(c,open));
      if(!data.checks.length)root.append(node('p','coverage-note','暂无未完成巡检事项。这不代表项目没有风险；请在项目内记录已做的检查与后续行动。'));
    }
  }catch(err){if(root.dataset.request===token)root.replaceChildren(node('p','coverage-note',err.message));}
}
function renderDetail(root,p,open,access){
  root.replaceChildren();root.append(btn('← 我的项目',()=>open('projects')));heading(root,p.name,`${p.country_name} · ${p.industry_name} · ${p.stage_name}`,p.can_edit?[btn('编辑项目',()=>projectForm(p,()=>open('projects/'+p.id)))]:[]);
  const actions=node('div','workspace-quick');actions.append(btn('导出项目记录',()=>download('guard-project-'+p.id+'.json',JSON.stringify(p,null,2),'application/json;charset=utf-8')));if(!access.staff)actions.append(link('提交项目研判需求 →',`/member?service=project_support&project_id=${p.id}#services`,false,'text-link'));root.append(actions);
  const tabs=node('nav','project-tabs');tabs.setAttribute('aria-label','项目资料');const panels=[];for(const [key,label]of [['profile','概况'],['notices','依赖与资源'],['checks','风险与巡检'],['context','研判与服务'],['actions','计划与行动'],['activity','活动记录']]){const panel=node('section','project-panel');panel.hidden=key!=='profile';panel.id='project-panel-'+key;const button=btn(label,()=>{for(const [k,b,s]of panels){s.hidden=k!==key;b.setAttribute('aria-current',k===key?'page':'false');}if(key==='context'&&!panel.dataset.loaded){panel.dataset.loaded='1';loadContext(panel.querySelector('[data-background]'),p);}});button.setAttribute('aria-controls',panel.id);button.setAttribute('aria-current',key==='profile'?'page':'false');tabs.append(button);panels.push([key,button,panel]);}root.append(tabs,...panels.map(x=>x[2]));
  const profile=panels[0][2],facts=node('dl','notice-facts');for(const [key,value]of [['项目位置',p.location],['项目负责人',p.manager],['更新时间',dateText(p.updated_at)]])facts.append(node('dt','',key),node('dd','',value||'尚未填写'));profile.append(facts,node('h3','','关键依赖'));
  for(const d of p.dependencies){const c=node('article','service-card');c.append(node('h3','',`${kinds[d.kind]} · ${d.name}`),node('p','',d.aliases.length?'别名：'+d.aliases.join(' / '):'未填写别名'));profile.append(c);}if(!p.dependencies.length)profile.append(node('p','coverage-note','尚未登记具体地点、路线、设施或合作方。先补充依赖，巡检才有明确对象。'));if(p.note)profile.append(node('h3','','项目备注'),node('p','service-copy',p.note));
  const notices=panels[1][2];notices.append(node('h3','','与本项目关联的采购'),node('p','coverage-note','此处保留加入项目时的公告快照，方便回顾当时依据。最新更正、资格和截止时刻请核对官方原文。'),btn('到采购检索中关联公告 →',()=>open('notices')));for(const n of p.notices){const c=node('article','service-card');c.append(node('h3','',n.title),node('p','',`${n.country_name} · ${n.stage_name} · 公告编号 ${n.reference||'未提供'}`),node('p','',`截止日期 ${n.deadline||'待核实'} · 保存 ${dateText(n.snapshot_at)}`),link('核对官方原文 ↗',n.url,true,'text-link'));notices.append(c);}if(!p.notices.length)notices.append(node('p','coverage-note','还没有关联采购。打开任一公告详情，点击“加入项目”即可关联已有项目或新建项目。'));
  const checks=panels[2][2];checks.append(node('h3','','巡检记录与下一步行动'),node('p','coverage-note','每次核对记录涉及对象、观察、证据链接与处理行动。客户自录与 GUARD 团队核验结果分别标明。'));if(p.can_edit)checks.append(btn('新增巡检事项 ＋',()=>checkForm(p,{},()=>open('projects/'+p.id)),'button button-small'));for(const item of p.checks){const c=checkCard(item,open);if(item.evidence_url)c.append(link('查看记录的证据 ↗',item.evidence_url,true,'text-link'));c.append(node('p','coverage-note',item.attribution));if(p.can_edit)c.append(btn('更新记录 / 处理结果',()=>checkForm(p,item,()=>open('projects/'+p.id))));checks.append(c);}if(!p.checks.length)checks.append(node('p','coverage-note','尚无巡检记录。可从路线通行、供电、合作方和合同节点等事项开始核对。'));
  const context=panels[3][2],background=node('div');
  background.dataset.background='true';
  const related=p.notice_services||[];
  context.append(node('h3','','本项目的研判与服务'));
  const serviceLink=s=>link(s.title+' · '+s.status_name+' · '+s.next_action+' →',
    '/member?request_id='+s.id+'#services',false,'project-service-link');
  for(const s of p.services)context.append(serviceLink(s));
  if(!p.services.length)context.append(node('p','coverage-note','暂无直接委托。可在项目页上方提交研判需求。'));
  if(related.length){
    context.append(node('h3','','同一采购公告的委托'),node('p','coverage-note','以下为你此前就关联公告提交的需求，不会自动变成本项目的委托。'));
    for(const s of related)context.append(serviceLink(s));
  }
  context.append(background);
  const actionsPanel=panels[4][2];actionsPanel.append(node('h3','','计划与行动'),node('p','coverage-note','行动与巡检共用同一记录；完成时填写处理结果。'));
  if(p.can_edit)actionsPanel.append(btn('新增行动',()=>checkForm(p,{},()=>open('projects/'+p.id)),'button'));
  for(const item of p.checks.filter(c=>c.status!=='done')){const row=checkCard(item,open);if(p.can_edit)row.append(btn('更新行动',()=>checkForm(p,item,()=>open('projects/'+p.id))));actionsPanel.append(row);}
  if(!p.checks.some(c=>c.status!=='done'))actionsPanel.append(node('p','coverage-note','暂无未完成行动。'));
  const activity=panels[5][2];activity.append(node('h3','','已有记录的时间线'),node('p','coverage-note','展示项目创建、当前记录更新和公告保存时间；不代表完整历史审计。'));
  const history=[{at:p.created_at,text:'创建项目资料'},{at:p.updated_at,text:'最近更新项目资料'},...p.notices.map(n=>({at:n.snapshot_at,text:'保存采购快照：'+n.title})),...p.checks.map(c=>({at:c.updated_at,text:'巡检：'+c.title+' · '+c.status_name}))].filter(x=>x.at).sort((a,b)=>new Date(b.at)-new Date(a.at));
  for(const item of history)activity.append(node('p','guard-timeline-item',dateText(item.at)+' · '+item.text));
  // Keep dependencies and procurement together; move actual nodes, preserving handlers.
  const dependencyTitle=[...profile.querySelectorAll('h3')].find(h=>h.textContent==='关键依赖');
  if(dependencyTitle){const nodes=[];let current=dependencyTitle;while(current&&!(current!==dependencyTitle&&current.tagName==='H3')){nodes.push(current);current=current.nextSibling;}notices.prepend(...nodes);}
  if(p.services.length||related.length){
    profile.append(node('h3','','关联研究与服务'),
      btn(`项目委托 ${p.services.length} 条 · 同公告委托 ${related.length} 条 →`,()=>panels[3][1].click(),'text-link'));
  }
}
async function loadContext(root,p){root.replaceChildren(node('h3','','同国公开动态'),node('p','coverage-note','这些信息仅供背景阅读，不代表已影响项目。'));try{const data=await api('/api/member/projects/'+p.id+'/context');for(const item of data.items){const c=node('article','service-card');c.append(link(item.title,item.url,true,'text-link'),node('p','',`${item.source} · ${dateText(item.published_at||item.fetched_at)}`));root.append(c);}if(!data.items.length)root.append(node('p','coverage-note','当前公开资讯中尚无该国近期条目。没有条目不代表当地没有变化。'));}catch(err){root.append(node('p','coverage-note',err.message));}root.append(node('h3','','沿着项目继续研究'));const links=node('div','workspace-quick');for(const [path,label]of [['guides','国别指南'],['research','专题研究'],['procedures','办事参考']])links.append(link(label,`/${path}?country=${encodeURIComponent(p.country)}`,false,'quiet-button'));root.append(links);}
async function projectForm(p={},saved,noticeId=null){const d=dialog(p.id?'编辑项目':'登记项目'),status=node('p');status.setAttribute('role','status');d.append(status);try{const m=await meta(),form=node('form','project-form');form.append(field('项目名称','name',p.name||'', 'input',200,true),selectField('国家','country',m.countries.map(x=>[x.code,x.name]),p.country||'GHA'),selectField('行业','industry',m.industries.map(x=>[x.code,x.name]),p.industry||'infrastructure'),selectField('业务阶段','stage',Object.entries(m.stages),p.stage||'investigating'),field('具体位置 / 省州','location',p.location),field('项目负责人','manager',p.manager,'input',100));const deps=node('div','project-dependencies');form.append(node('h3','','关键依赖'),node('p','coverage-note','登记实际地点、运输路线、服务商或设施名称；别名可填英文、法文或缩写。'),deps);
  function depRow(value={}){const row=node('div','project-dependency');row.append(selectField('依赖类型','kind',Object.entries(kinds),value.kind||'site'),field('依赖名称','name',value.name||'','input',200,true),field('别名（逗号分隔）','aliases',(value.aliases||[]).join(', '),'input',1200),btn('移除本项',()=>row.remove()));deps.append(row);}
  for(const value of p.dependencies||[])depRow(value);form.append(btn('添加关键依赖 ＋',()=>{if(deps.children.length<30)depRow();}),field('项目备注','note',p.note||'','textarea',5000));const submit=node('button','button','保存项目');submit.type='submit';form.append(submit);d.append(form);
  form.addEventListener('submit',async e=>{e.preventDefault();submit.disabled=true;const values={};for(const key of ['name','country','industry','stage','location','manager','note'])values[key]=form.querySelector(`[name="${key}"]`).value.trim();values.dependencies=[...deps.children].map(row=>({kind:row.querySelector('[name=kind]').value,name:row.querySelector('[name=name]').value.trim(),aliases:row.querySelector('[name=aliases]').value.split(/[,，]/).map(x=>x.trim()).filter(Boolean)}));values.revision=p.revision||1;
    try{const result=await api('/api/member/projects'+(p.id?'/'+p.id:''),{method:p.id?'PUT':'POST',body:JSON.stringify(values)});if(noticeId){try{await api(`/api/member/projects/${result.id}/notices/${noticeId}`,{method:'PUT'});}catch(err){form.remove();status.textContent='项目已保存，公告尚未关联：'+err.message;d.append(btn('进入已保存的项目',()=>{d.close();saved(result);},'button'));return;}}d.close();saved(result);}catch(err){status.textContent=err.message;submit.disabled=false;}});
}catch(err){status.textContent=err.message;}}
function checkForm(p,item,saved){const d=dialog(item.id?'更新巡检记录':'新增巡检事项'),form=node('form','project-form');form.append(field('巡检事项','title',item.title||'','input',160,true),field('涉及依赖 / 核对对象','dependency',item.dependency||'','input',300),field('观察到的变化 / 待核实问题','observation',item.observation||'','textarea',3000),field('证据原文链接（选填）','evidence_url',item.evidence_url||'','input',1000),field('下一步行动 / 已完成的处理结果','action',item.action||'','textarea',3000));const due=field('计划核对日期','due_date',item.due_date||'');due.querySelector('input').type='date';form.append(due,selectField('处理状态','status',[['open','待核对'],['watching','持续跟踪'],['done','已完成']],item.status||'open'));const submit=node('button','button','保存巡检记录'),status=node('p');status.setAttribute('role','status');submit.type='submit';form.append(submit,status);d.append(form);form.addEventListener('submit',async e=>{e.preventDefault();submit.disabled=true;const body=Object.fromEntries(new FormData(form));body.due_date=body.due_date||null;body.revision=item.revision||1;try{await api(`/api/member/projects/${p.id}/checks`+(item.id?'/'+item.id:''),{method:item.id?'PUT':'POST',body:JSON.stringify(body)});d.close();saved();}catch(err){status.textContent=err.message;submit.disabled=false;}});}
export async function assignNotice(noticeId){const d=dialog('把采购线索加入项目'),status=node('p');status.setAttribute('role','status');d.append(status);try{const [data,notice]=await Promise.all([api('/api/member/projects'),api('/api/member/procurement/'+noticeId)]);if(!data.can_edit){status.textContent='请先开通对应情报权益。';return;}const form=node('form','project-form');if(data.items.length){const field=selectField('选择已有项目','project',data.items.filter(p=>p.stage!=='archived').map(p=>[String(p.id),p.name]));if(field.querySelector('select').options.length){const submit=node('button','button','关联到该项目');submit.type='submit';form.append(field,submit);form.addEventListener('submit',async e=>{e.preventDefault();submit.disabled=true;try{const id=form.elements.project.value;await api(`/api/member/projects/${id}/notices/${noticeId}`,{method:'PUT'});status.textContent='已关联。';form.remove();d.append(btn('进入该项目 →',()=>{d.close();location.hash='projects/'+id;},'text-link'));}catch(err){status.textContent=err.message;submit.disabled=false;}});}}form.append(btn('从这条线索登记新项目 ＋',()=>{d.close();projectForm({name:notice.title.slice(0,200),country:notice.country},p=>{location.hash='projects/'+p.id;},noticeId);}));d.append(form);}catch(err){status.textContent=err.message;}}
