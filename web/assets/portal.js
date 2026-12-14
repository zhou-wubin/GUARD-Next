import {$,api,contentCard,node} from './product-core.js';
try { const data=await api('/api/public/content?kind=activities&timing=upcoming&limit=3');$('home-activities').replaceChildren(...data.items.map(contentCard)); if (!data.items.length) $('home-activities').append(node('p','coverage-note','新的会议展览线索正在核实，可先查看培训与课程目录。')); }
catch (_) {$('home-activities').textContent='活动线索暂时无法读取，可进入会议展览栏目继续查看。';}
