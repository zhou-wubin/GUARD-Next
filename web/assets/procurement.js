import {$,node,link,api} from './product-core.js';
try {
  const data=await api('/api/public/procurement');
  $('procurement-indexed').textContent=data.indexed_count;
  $('procurement-active').textContent=data.active_count;
  $('procurement-preview').replaceChildren(...data.items.map((item,index)=>{
    const card=node('article','directory-card');card.append(node('span','label',`${item.country_name} / ${item.category_name}`),node('h3','',item.title),node('p','',`${item.stage_name} · 截止日期 ${item.deadline || '见会员详情'}`),link('核对公告与跟进 →',data.preview_keys?.[index]?'/member#notices/'+data.preview_keys[index]:'/member#notices',false,'card-link'));return card;
  }));
  if ($('preview-count')) $('preview-count').textContent=data.items.length;
  if (!data.items.length) $('procurement-preview').append(node('p','coverage-note','后台采集正在更新，会员工作台可查看当前收录情况。'));
} catch (_) {$('procurement-preview').textContent='精选预览暂时无法读取，请稍后刷新。';}
