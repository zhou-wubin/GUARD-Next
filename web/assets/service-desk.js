import {node,link,api,dateText} from './product-core.js';
const names={procurement:'情报订阅咨询',monitoring:'项目监测评估',research:'专题研究委托',project_support:'项目研判委托'};
function field(label,tag,name,max,required=false){const wrap=node('label','',label),input=node(tag);input.name=name;input.maxLength=max;input.required=required;wrap.append(input);return wrap;}
function action(text,fn){const b=node('button','quiet-button',text);b.type='button';b.addEventListener('click',fn);return b;}
export async function renderServices(root,access){
  root.replaceChildren(node('h2','','我的服务'),node('p','coverage-note','这里记录需求、方案报价、客户确认与交付进度。账号可持续查看自己的服务记录。报价、付款和具体产品权益分别处理，以确认的方案和账号权益为准。'));
  if(access.staff){root.append(['admin','operator'].includes(access.role)?link('前往客户服务运营 →','/admin/#/client-services',false,'button'):node('p','coverage-note','客户服务由运营团队处理。'));return;}
  const message=node('p','coverage-note'),list=node('div'),newBox=node('details','service-new'),summary=node('summary','','提交新需求');newBox.append(summary);
  const form=node('form','service-form'),choice=node('label','','服务类型'),select=node('select');select.name='service';for(const [key,name]of Object.entries(names))select.append(new Option(name,key));select.value=new URLSearchParams(location.search).get('service')||'research';choice.append(select);
  form.append(choice,field('需求名称','input','title',160,true),field('关注国家 / 地区','input','country',100),field('所属行业','input','industry',100),field('希望解决什么问题、希望何时完成','textarea','brief',3000,true));
  const submit=node('button','button','提交需求'),status=node('p');status.setAttribute('role','status');submit.type='submit';form.append(submit,status);newBox.append(form);root.append(message,list,newBox);
  let data;
  try{data=await api('/api/member/services');}catch(err){message.textContent=err.message;return;}
  message.textContent=data.items.length?`${data.items.length} 条服务记录。点击查看方案、补充需求或阅读运营回复。`:'还没有服务记录。提交一次需求后，可在这里跟踪后续处理。';
  const params=new URLSearchParams(location.search);if(!data.items.length||params.has('service'))newBox.open=true;
  const projectId=params.get('project_id');let linkedProject=null;
  if(/^\d+$/.test(projectId||'')){try{linkedProject=await api('/api/member/projects/'+projectId);form.elements.title.value=('项目研判：'+linkedProject.name).slice(0,160);form.elements.country.value=linkedProject.country_name;form.elements.industry.value=linkedProject.industry_name;form.elements.brief.value='关联项目：'+linkedProject.name+'\n业务阶段：'+linkedProject.stage_name+'\n希望核对的问题：';newBox.open=true;}catch(err){status.textContent=err.message;}}
  for(const item of data.items){const card=node('article','service-card'),top=node('div','service-card-top');top.append(node('span','tag',item.service_name),node('span','service-state',item.status_name));card.append(top,node('h3','',item.title),node('p','',`${[item.country,item.industry].filter(Boolean).join(' · ')||'待沟通具体需求'} · 更新 ${dateText(item.updated_at)}`),action('查看进度与沟通 →',()=>openDetail(item.id,()=>renderServices(root,access))));list.append(card);}
  const requested=params.get('request_id');if(/^\d+$/.test(requested||'')&&data.items.some(x=>String(x.id)===requested)){const url=new URL(location.href);url.searchParams.delete('request_id');history.replaceState({},'',url);openDetail(Number(requested),()=>renderServices(root,access));}
  form.addEventListener('submit',async e=>{e.preventDefault();submit.disabled=true;try{const body=Object.fromEntries(new FormData(form));if(linkedProject)body.project_id=linkedProject.id;await api('/api/member/services',{method:'POST',body:JSON.stringify(body)});await renderServices(root,access);}catch(err){status.textContent=err.message;submit.disabled=false;}});
}
async function openDetail(id,refresh){
  document.getElementById('service-dialog')?.remove();const dialog=node('dialog','notice-dialog');dialog.id='service-dialog';const top=node('div','dialog-top'),close=action('关闭 ×',()=>dialog.close()),body=node('div');top.append(node('span','','SERVICE RECORD'),close);dialog.append(top,body);document.body.append(dialog);dialog.addEventListener('close',()=>{dialog.remove();refresh();},{once:true});dialog.showModal();
  async function load(){body.textContent='正在读取服务记录…';try{const item=await api('/api/member/services/'+id);body.replaceChildren(node('h2','',item.title),node('p','service-state',`${item.service_name} · ${item.status_name}`),node('p','service-copy',item.brief));
    if(item.scope){const quote=node('section','service-quote');quote.append(node('h3','','服务方案'),node('p','',`报价：人民币 ${item.quote_cny??'待确认'} 元 · 交付日期：${item.due_date||'待确认'}`),node('p','service-copy',item.scope),node('p','coverage-note','报价确认不代表已付款或自动开通产品权益；付款方式与凭证由运营另行确认。'));body.append(quote);
      if(item.status==='quoted'){const confirm=action('确认上述报价、范围与交付日期',async()=>{confirm.disabled=true;try{await api('/api/member/services/'+id+'/confirm',{method:'POST',body:JSON.stringify({revision:item.revision})});load();}catch(err){error.textContent=err.message;confirm.disabled=false;}}),error=node('p');error.setAttribute('role','alert');quote.append(confirm,error);}
    }
    body.append(node('h3','','沟通与交付记录'));for(const m of item.messages){const entry=node('article','service-message');entry.append(node('p','coverage-note',`${({customer:'你',team:'GUARD 运营',system:'流程记录'})[m.role]} · ${dateText(m.created_at)}`),node('p','service-copy',m.body));body.append(entry);}if(!item.messages.length)body.append(node('p','coverage-note','需求已登记，等待运营接手。'));
    if(item.status!=='closed'){const form=node('form'),input=field('补充需求 / 回复运营','textarea','body',3000,true),submit=node('button','button','发送补充'),status=node('p');status.setAttribute('role','status');submit.type='submit';form.append(input,submit,status);body.append(form);form.addEventListener('submit',async e=>{e.preventDefault();submit.disabled=true;try{await api('/api/member/services/'+id+'/messages',{method:'POST',body:JSON.stringify({revision:item.revision,body:form.elements.body.value})});load();}catch(err){status.textContent=err.message;submit.disabled=false;}});}
  }catch(err){body.textContent=err.message;}}
  load();
}
