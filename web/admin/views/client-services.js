import {api,can,navigate,html,mount,toast,fmtDate} from '../admin.js';
const states={submitted:'已提交',clarifying:'需求沟通',quoted:'待确认方案',confirmed:'方案已确认',in_progress:'服务进行中',delivered:'已交付',closed:'已结束'};
const transitions={submitted:['submitted','clarifying','quoted','closed'],clarifying:['clarifying','quoted','closed'],quoted:['quoted','clarifying','closed'],confirmed:['confirmed','in_progress','closed'],in_progress:['in_progress','delivered','closed'],delivered:['delivered','closed'],closed:['closed']};
export async function render(root,params={}){
  const status=Object.hasOwn(states,params.status||'')?params.status:'';
  const offset=Math.max(0,Number.parseInt(params.offset,10)||0);
  const data=await api('/admin/client-services?'+new URLSearchParams({status,offset}));
  if(root.dataset.route!=='client-services')return;
  const total=Object.values(data.counts).reduce((a,b)=>a+b,0);
  mount(root,html`
    <div class="page-head"><div><h1>客户服务</h1><p>受理需求、沟通方案、跟进交付。客户在「我的服务」确认方案并查看结果。</p></div>
      <a class="btn" href="#/overview">运营概览</a></div>
    <div class="info-note">方案确认、付款和产品授权分别办理。内部备注仅供运营使用。</div>
    <nav class="service-tabs" aria-label="按服务进度筛选">
      ${Object.entries({'':'全部',...states}).map(([key,label])=>html`<a href="#/client-services${key?'?status='+key:''}" aria-current="${key===status?'page':'false'}">${label} <b>${key?(data.counts[key]||0):total}</b></a>`)}
    </nav>
    <div id="service-queue" class="card flat table-wrap">
      ${data.items.length?html`<table><thead><tr><th>客户与需求</th><th>类型 / 状态</th><th>下一步</th><th>负责人</th><th>更新</th><th>操作</th></tr></thead>
      <tbody>${data.items.map(x=>html`<tr><td>${x.title}<div class="small muted">${x.customer} · ${x.username}</div></td>
        <td>${x.service_name}<div class="small">${x.status_name}</div></td><td>${x.next_action}</td>
        <td>${data.owners.find(o=>o.id===x.owner_id)?.name||'待分配'}</td><td>${fmtDate(x.updated_at,true)}</td>
        <td><button class="btn sm" data-open="${x.id}">${x.status==='closed'?'查看':'处理'}</button></td></tr>`)}</tbody></table>`
        :html`<p class="muted">当前没有${states[status]||''}需求。客户从客户中心提交后会显示在这里。</p>`}
    </div>
    <div class="actions">
      ${offset?html`<button class="btn" id="service-prev">上一页</button>`:''}
      <span class="small muted">共 ${data.total} 条</span>
      ${offset+data.limit<data.total?html`<button class="btn" id="service-next">下一页</button>`:''}
    </div>
    <section id="service-edit" class="card" hidden></section>`);
  const queue=root.querySelector('#service-queue'),editor=root.querySelector('#service-edit');
  const page=delta=>navigate('client-services',{status,offset:Math.max(0,offset+delta)});
  root.querySelector('#service-prev')?.addEventListener('click',()=>page(-data.limit));
  root.querySelector('#service-next')?.addEventListener('click',()=>page(data.limit));
  let seq=0;
  queue.querySelectorAll('[data-open]').forEach(b=>b.addEventListener('click',async()=>{
    const request=++seq;
    try{await edit(Number(b.dataset.open),request);}
    catch(err){if(request===seq)toast(err.message,'error');}
  }));
  async function edit(id,request){
    const item=await api('/admin/client-services/'+id);
    if(!editor.isConnected||request!==seq)return;
    editor.hidden=false;
    const locked=!!item.confirmed_at;
    const customer=data.items.find(row=>row.id===id);
    const product=({procurement:'intelligence',monitoring:'monitoring'})[item.service]||'research';
mount(editor,html`<div class="section-head"><h2>#${item.id} · ${item.title}</h2>
    ${can('admin')?html`<a href="#/entitlements?customer=${item.user_id}&product=${product}">核对该客户权益 →</a>`:''}</div>
    <p>${customer.customer} · ${customer.username} · ${item.status_name}</p>
    <p class="info-note">${item.next_action}</p>
    ${item.project_id?html`<p>客户个人项目 #${item.project_id} · 仅处理客户提交的资料，未授权查看私有台账。</p>`:''}
    ${item.notice_id?html`<a href="/member#notices/${item.notice_id}" target="_blank" rel="noopener">核对采购公告 #${item.notice_id} ↗</a>`:''}<p>${item.country} · ${item.industry}</p><p style="white-space:pre-wrap;overflow-wrap:anywhere">${item.brief}</p>${item.park?html`<div class="info-note"><strong>关联候选园区</strong><p><a href="/parks/${encodeURIComponent(item.park.park_id)}" target="_blank" rel="noopener noreferrer">${item.park.snapshot.name}</a> · ${item.park.snapshot.country_zh}</p><p class="small muted">提交时资料整理日期：${item.park.snapshot.reviewed_at||'未提供'}。此为提交时资料快照，条件需另行核实。</p></div>`:''}<form id="service-review" class="form"><div class="grid two"><label class="field">负责人<select name="owner_id"><option value="">待分配</option>${data.owners.map(o=>html`<option value="${o.id}" ${o.id===item.owner_id?'selected':''}>${o.name}</option>`)}</select></label><label class="field">处理状态<select name="status">${transitions[item.status].map(k=>html`<option value="${k}">${states[k]}</option>`)}</select></label><label class="field">报价（人民币整数元）<input name="quote_cny" type="number" min="0" max="100000000" step="1" value="${item.quote_cny??''}" ${locked?'readonly':''}></label><label class="field">交付日期<input name="due_date" type="date" value="${item.due_date||''}" ${locked?'readonly':''}></label></div><label class="field">具体服务范围 / 使用人数 / 权益期限<textarea name="scope" maxlength="5000" ${locked?'readonly':''}>${item.scope}</textarea></label><p class="small muted">${locked?'客户已确认，金额、范围和日期不能覆盖。变更需另建需求重新确认。':'报价须填写负责人、金额、具体范围和交付日期。客户确认后才能开始执行。'}</p><label class="field">对客户的回复 / 交付说明<textarea name="reply" maxlength="3000" placeholder="客户将看到这段内容；交付时须说明交付成果与查看方式。"></textarea></label><label class="field">内部处理备注（客户不可见）<textarea name="internal_note" maxlength="3000">${item.internal_note}</textarea></label><button class="btn primary" type="submit">保存并更新客户进度</button><p id="service-error" role="alert"></p></form><h3>客户可见记录</h3>${item.messages.map(m=>html`<div class="info-note"><div class="small muted">${({customer:'客户',team:'运营',system:'流程记录'})[m.role]} · ${fmtDate(m.created_at,true)}</div><p style="white-space:pre-wrap;overflow-wrap:anywhere">${m.body}</p></div>`)}`);
editor.scrollIntoView({behavior:'smooth',block:'start'});const form=editor.querySelector('form');
if(item.status==='closed'){
  for(const field of form.elements)field.disabled=true;
  form.querySelector('[type=submit]').hidden=true;
  return;
}
const updateLabel=()=>{
  const next=form.elements.status.value;
  form.querySelector('[type=submit]').textContent=next==='quoted'?'发送方案给客户':next==='delivered'?'提交交付说明':next==='closed'?'结束服务':'保存处理进度';
  form.elements.reply.required=next==='delivered'&&item.status!=='delivered';
};
form.elements.status.addEventListener('change',updateLabel);
updateLabel();
form.addEventListener('submit',async e=>{e.preventDefault();e.submitter.disabled=true;const values=Object.fromEntries(new FormData(form));const body={...values,owner_id:values.owner_id?Number(values.owner_id):null,quote_cny:values.quote_cny!==''?Number(values.quote_cny):null,due_date:values.due_date||null,revision:item.revision};try{await api('/admin/client-services/'+id,{method:'PUT',body});toast('客户服务记录已更新');
if(editor.isConnected&&seq===request){
  if(status&&status!==body.status)navigate('client-services',{status:body.status});
  else await render(root,params);
}}catch(err){if(seq===request)editor.querySelector('#service-error').textContent=err.message;e.submitter.disabled=false;}});
}
}
