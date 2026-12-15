import {$,api,link,node} from './product-core.js';

async function tenders() {
  const root = $('front-tenders');
  try {
    const data = await api('/api/public/procurement');
    root.replaceChildren(...data.items.map((item,index)=>{
      const key = data.preview_keys?.[index];
      const card = node('article','front-item');
      card.append(node('span','',item.country_name+' · '+item.category_name),
        node('h3','',item.title),
        node('p','',item.stage_name+' · '+(item.deadline?'截止 '+item.deadline:'日期待核实')),
        link('核对公告与跟进 →',key?'/member#notices/'+key:'/procurement'));
      return card;
    }));
    if (!data.items.length) root.append(node('p','','暂无精选采购公告。'));
  } catch { root.textContent='公告暂时无法读取，请前往采购频道重试。'; }
}
async function events() {
  const root = $('home-activities');
  try {
    const data = await api('/api/public/content?kind=activities&timing=upcoming&limit=3');
    root.replaceChildren(...data.items.map(item=>{
      const card = node('article','front-item');
      card.append(link(item.title,'/library/'+encodeURIComponent(item.slug)),node('p','',item.event_start||'时间待核实'));
      return card;
    }));
    if (!data.items.length) root.append(node('p','','暂无已公布的近期活动。'));
  } catch { root.textContent='活动暂时无法读取，请前往会议展览查看。'; }
}
tenders();
events();
