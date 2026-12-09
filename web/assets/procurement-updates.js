import {node,link,dateText} from './product-core.js';

export function updateCard(item,{openNotice,markRead}){
  const card=node('article','service-card'),top=node('div','service-card-top');
  top.append(node('span','tag',item.kind==='new'?'新增公告':'公告变更'),node('span','service-state',item.read?'已读':'未读'));
  card.append(top,node('h3','',item.notice.title),node('p','coverage-note',`${item.notice.country_name} · ${item.notice.category_name} · 入库 ${dateText(item.observed_at)}`),node('p','',item.reasons.join(' · ')));
  const value=v=>v==null||v===''?'未提供':String(v);
  if(item.changes.length){const facts=node('dl','notice-facts');for(const change of item.changes)facts.append(node('dt','',change.label),node('dd','',`${value(change.before_text)} → ${value(change.after_text)}`));card.append(facts);}
  if(item.body_changed)card.append(node('p','','公告正文有调整，请核对官方原文和附件。'));
  if(item.kind==='new')card.append(node('p','',`公告阶段：${item.notice.stage_name} · 截止日期：${item.notice.deadline||'待核实'}`));
  const actions=node('div','tag-row'),open=node('button','quiet-button','查看当前公告 →');open.type='button';open.addEventListener('click',()=>openNotice(item.notice_id));actions.append(open,link('核对官方原文 ↗',item.notice.url,true,'quiet-button'));
  if(!item.read){const read=node('button','quiet-button','标为已读'),status=node('p','coverage-note');status.setAttribute('role','status');read.type='button';read.addEventListener('click',async()=>{read.disabled=true;try{await markRead(item.id);top.lastChild.textContent='已读';read.remove();}catch(err){status.textContent=err.message;read.disabled=false;}});actions.append(read);card.append(status);}
  card.append(actions);return card;
}
