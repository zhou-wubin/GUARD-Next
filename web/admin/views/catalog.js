import {api,closeDrawer,fmtDate,html,mount,navigate,openDrawer,toast} from '../admin.js';

const statuses={conflict:'有冲突',pending:'待核验',accepted:'已采纳',rejected:'已驳回'};
const fields={name:'名称',area_ha:'总面积（公顷）',country:'国家',status:'运营状态',source_id:'来源编号',deadline:'截止日期',stage:'采购阶段'};
const label={construction:'建设中',historical:'历史记录',operational_reported:'记录显示运营',non_operational:'未运营',conflicting:'存在冲突',unverified:'待核实',tendering:'招标中',awarded:'已授标',announced:'预告'};
function value(raw,original=false){
  if (raw==null) return '尚无明确值';
  const x=JSON.parse(raw);
  if(original && typeof x==='string')return x;
  if(typeof x==='object')return JSON.stringify(x,null,2);
  return Object.hasOwn(label,x)?label[x]:String(x);
}

async function inspectClaim(id,refresh){
  const item=await api('/admin/catalog/'+id);
  const editable=['pending','conflict'].includes(item.review_status);
  const blocked=!item.can_accept;
  const drawer=openDrawer('核对证据',html`
    <section style="overflow-wrap:anywhere">
      <h2>${item.name}</h2><code>${item.business_code}</code>
      <p>${fields[item.field_name]} · ${statuses[item.review_status]}</p>
      <div class="card"><strong>标准值</strong><p>${value(item.normalized_value)}</p>
      ${item.verified!=null?html`<p>已采纳值 · ${value(item.verified)}</p>`:''}
      <strong>原始记录</strong><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${value(item.original_value,true)}</pre></div>
      <h3>来源与快照</h3><p>${item.locator}</p>
      ${item.notice_url?html`<p><a href="${item.notice_url}" target="_blank" rel="noopener noreferrer">世界银行采购公告 ↗</a> · 雷达记录 #${item.article_id}</p>`:''}
      ${item.sources.map(s=>html`<p>${s.title} · ${s.retrieved_at||'日期待核'} ${s.locator||''}</p>`)}
      <p class="muted">入库时间 · ${fmtDate(item.fetched_at,true)}</p>
      <details><summary>查看 SHA-256 与来源编号</summary><p>${item.sha256}</p><code>${item.source_url}</code></details>
      <h3>审核记录</h3>
      ${item.reviews.map(r=>html`<p>${fmtDate(r.reviewed_at,true)} · ${r.actor} · ${statuses[r.result]}<br>${r.reason}</p>`)}
    </section>
    ${editable?html`<form class="form" id="claim-review">
      <label class="field"><span>核验依据</span><textarea required minlength="2" maxlength="500" rows="3"></textarea></label>
      <p class="muted">${blocked?'缺少明确结论或已有采纳值。可驳回错误记录，或保留待查。':'采纳只更新内部核验结果，不会自动公开。'}</p>
      <div class="actions"><button type="submit" value="reject" class="btn">驳回</button>
      ${blocked?'':html`<button type="submit" value="accept" class="btn primary">采纳标准值</button>`}</div>
      <p role="alert"></p></form>`:''}`);
  const form=drawer.querySelector('#claim-review');
  form?.addEventListener('submit',async event=>{
    event.preventDefault();
    if(!event.submitter||form.dataset.busy)return;
    form.dataset.busy='true';
    try{
      await api('/admin/catalog/'+id+'/review',{method:'POST',body:{accept:event.submitter.value==='accept',reason:form.querySelector('textarea').value,sha256:item.sha256}});
      closeDrawer();toast('已记录核验结果');refresh();
    }catch(e){form.querySelector('[role=alert]').textContent=e.message;delete form.dataset.busy;}
  });
}

export async function render(root,params){
  const status=Object.hasOwn(statuses,params.status)?params.status:'conflict';
  const offset=Math.max(0,Number.parseInt(params.offset)||0);
  const q=(params.q||'').slice(0,100),kind=params.kind||'';
  const query={status,offset,kind,q};
  const go=changes=>navigate('catalog',{...query,offset:0,...changes});
  const request=String(Number(root.dataset.catalogSeq||0)+1);
  root.dataset.catalogSeq=request;
  const data=await api('/admin/catalog?'+new URLSearchParams(query));
  if(root.dataset.catalogSeq!==request)return;
  const total=data.counts[status]||0;
  mount(root,html`
    <header class="page-head"><div><h1>数据目录与审核</h1>
      <p>共 ${data.domains.reduce((n,d)=>n+d.entities,0)} 个实体 · 规则核对来源编号和格式，业务事实由运营核验。所有审核结果仅供内部使用。</p></div>
      <button id="catalog-reset" class="btn">全部数据域</button></header>
    <section style="display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:10px">
      ${data.domains.map(d=>html`<button type="button" data-kind="${d.kind}" aria-pressed="${d.kind===kind}" class="btn ${kind===d.kind?'primary':''}" style="height:auto;display:grid;gap:5px;text-align:left;padding:12px;justify-content:stretch">
       <span>${d.label}</span><strong style="font-size:21px">${d.entities}</strong><span>${d.outstanding} 项待处理</span></button>`)}
    </section>
    <form class="filters" id="claim-search">
      <input aria-label="按名称或编号搜索" type="search" placeholder="名称、实体编号或来源编号" maxlength="100" value="${q}"/>
      <button class="btn" type="submit">搜索</button>
      ${Object.entries(statuses).map(([k,v])=>html`<button type="button" class="btn ${k===status?'primary':''}" data-status="${k}">${v} ${data.counts[k]||0}</button>`)}
    </form>
    <section class="guard-table-scroll">
    <table class="guard-data-table"><thead><tr><th>实体与统一编号</th><th>字段</th><th>标准值</th><th>记录时间</th><th>证据</th></tr></thead>
    <tbody>${data.items.map(row=>html`<tr><td>${row.name}<br><small class="muted">${row.business_code}</small></td>
      <td>${fields[row.field_name]}</td><td>${value(row.normalized_value)}</td>
      <td>${fmtDate(row.observed_at,true)}</td><td><button class="btn sm" data-claim="${row.id}">查看证据</button></td></tr>`)}</tbody></table>
    ${!data.items.length?html`<p class="card">没有匹配的字段记录。可以切换状态或数据域。</p>`:''}
    </section><div class="actions">
      ${offset?html`<button class="btn" data-page="${Math.max(0,offset-25)}">上一页</button>`:''}
      <span>共 ${total} 条</span>
      ${offset+25<total?html`<button class="btn" data-page="${offset+25}">下一页</button>`:''}</div>`);
  root.querySelector('#claim-search').onsubmit=e=>{e.preventDefault();go({q:e.target.querySelector('input').value.trim()});};
  root.querySelector('#catalog-reset').onclick=()=>go({kind:'',q:''});
  for(const b of root.querySelectorAll('[data-kind]'))b.onclick=()=>go({kind:b.dataset.kind});
  for(const b of root.querySelectorAll('[data-status]'))b.onclick=()=>go({status:b.dataset.status});
  for(const b of root.querySelectorAll('[data-page]'))b.onclick=()=>go({offset:b.dataset.page});
  for(const b of root.querySelectorAll('[data-claim]'))b.onclick=()=>inspectClaim(b.dataset.claim,()=>go({offset:offset&&data.items.length===1?offset-25:offset})).catch(e=>toast(e.message));
}
