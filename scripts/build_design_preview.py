"""Build an offline preview from the real application modules and demo fixtures.

No server, credentials or production records are used. The output visibly marks
every view as a demonstration. Rebuild after editing application source.
"""
import base64
import json
from pathlib import Path
import posixpath
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from qianshao import taxonomy as tx,focus
from qianshao.country_profiles import PROFILES,REGION_ZH

root=Path(__file__).resolve().parents[1];web=root/'web';output=root/'design-preview';output.mkdir(exist_ok=True)
countries=['GHA','KEN','ZMB','NGA','TZA','ZAF','CIV','MOZ']
names=['城市供水管网升级与修复工程','医疗设备采购与医院设施改造','矿区道路及物流设施建设','太阳能与储能系统设备采购','城市道路排水系统改造','港口配套仓储及运输服务','农业灌溉与农机采购计划','公共建筑节能改造工程']
items=[]
for i,(c,title) in enumerate(zip(countries,names)):
    detail={'issuer':tx.COUNTRY_ZH[c]+'公共采购机构（演示）','amount':'USD '+str(12+i*7)+' million（演示）','deadline':f'2027-01-{7+i:02d}','days_left':25+i,'stage':'tendering'}
    items.append({'id':i+1,'title':title,'country':c,'countries':[c],'industry':'infrastructure' if i%2==0 else 'energy','opportunity_type':'market','kind':'opportunity','summary':'仅用于检查界面的虚构公告。项目、采购方、金额与日期均为演示数据，不构成实际商机。','event_date':'2026-12-13','data_status':'prototype_demo','evidence_level':'report','review_status':'unreviewed','focus_industry':'','match':{'level':['high','medium','low'][i%3],'reasons':['同国项目与行业方向相符（演示）'],'signals':[]},'detail':detail,'opportunity_detail':detail,'articles':[{'title':'演示公告原文入口','url':'https://example.com/demo-notice','source':'演示来源','published_at':'2026-12-13'}]})
projects=[{'id':i+1,'code':f'G{str(i+1).zfill(3)}','name':name,'country':countries[i%8],'industry':'infrastructure','segment':'','subtype':'','status':['prospect','construction','operating'][i%3],'owner':'演示团队','location':'演示地点','followed':False,'note':'界面演示资料','data_status':'prototype_demo','dependencies':[{'id':i+1,'kind':'site','name':'项目所在地（演示）','aliases':[],'mechanism':'','note':''}],'relation_counts':{'pending':i%3,'indirect':i%2}} for i,name in enumerate(['阿克拉市政道路项目','内罗毕供水管网项目','铜带省物流配套项目','拉各斯分布式光伏项目','达累斯萨拉姆仓储项目','德班公共建筑改造'])]
decisions=[]
for i in range(3):
    decisions.append({'decision_id':i+1,'project':projects[i],'event':{'title':['项目运输路线出现临时施工安排','采购资格文件需进一步核对','当地合作方更新了交付计划'][i]},'sample':True,'revision':1,'updated_at':'2026-12-13T08:30:00','status':'published' if i==0 else 'draft','match':{'tier':'pending','questions':['请核对官方通知与现场安排'],'missing':[],'basis':[]},'review':{'outcome':'confirmed','note':'仅用于界面演示，非真实项目影响。','disruption':{'detail':'演示记录：需重新核对物流时间安排。'}} if i==0 else None})
rows=[]
for i,(iso,name) in enumerate(tx.COUNTRY_ZH.items()):
    risk=i%8 if iso in countries else 0;opportunity=i%4 if iso in countries else 0
    rows.append({'country':iso,'name':name,'region':PROFILES[iso][0],'heat':{'score':risk*2,'level':'high' if risk>=5 else 'medium' if risk>=3 else 'low' if risk else 'none'},'risk':risk,'opportunity':opportunity,'risk_prev':risk,'active':bool(risk or opportunity),'projects':1 if iso in countries else 0,'pending':0,'direct':0,'local_sources':2 if iso in countries else 0,'coverage_gap':False,'severity':{'high':risk//3,'medium':risk//2},'top_tags':[],'china_related':0,'last_event':'2026-12-13','focus':iso in countries,'followed':False})
fixture={'meta':tx.meta()|{'focus':focus.meta()},'items':items,'projects':projects,'decisions':decisions,'atlas':{'countries':rows,'regions':REGION_ZH,'comparable':False,'focus_total':12,'rule':'演示热度，用于检查界面与交互','totals':{'countries':54,'active':len(countries),'project_countries':len(countries),'risk':sum(x['risk'] for x in rows),'opportunity':sum(x['opportunity'] for x in rows),'high':8,'risk_prev':0,'coverage_gaps':0}}}

mock=r'''
const fixture=FIXTURE;
window.fetch=async(input,init={})=>{
 const u=new URL(String(input),location.href),p=u.pathname,q=u.searchParams;let data;
 if(!p.startsWith('/api/'))throw Error('离线预览不连接外部服务');
 if(init.method&&!['GET','HEAD'].includes(init.method)&&p!=='/api/v1/ask/chat')return new Response(JSON.stringify({detail:'离线样式预览不保存业务数据。'}),{status:403,headers:{'Content-Type':'application/json'}});
 if(p==='/api/auth/me')data={username:'design-preview',display_name:'界面预览',role:'admin',role_zh:'演示账号'};
 else if(p==='/api/meta')data=fixture.meta;
 else if(p==='/api/stats')data={projects:fixture.projects.length,pending:2,unread:3,events:8,articles:24,last_run:{finished_at:'2026-12-13T09:15:00'}};
 else if(p==='/api/radar'){
  let rows=fixture.items.filter(e=>(!q.get('country')||e.country===q.get('country'))&&(!q.get('industry')||e.industry===q.get('industry'))&&(!q.get('q')||(e.title+e.detail.issuer).includes(q.get('q'))));
  data={items:rows,scope:'all',rule:'演示数据：匹配只说明值得核对，不代表机会成立。',totals:{all:8,shown:rows.length,high:3,medium:3,countries:8,open_deadlines:8,due_soon:6,with_amount:8},by_country:rows.map(x=>[x.country,1]),by_type:[['market',rows.length]],by_stage:[['tendering',rows.length]]};
 }else if(/^\/api\/events\/\d+$/.test(p))data=fixture.items.find(e=>e.id===Number(p.split('/').at(-1)));
 else if(p==='/api/projects')data=fixture.projects;
 else if(p.startsWith('/api/v1/decisions'))data=q.get('publication')==='published'?fixture.decisions.filter(x=>x.status==='published'):q.get('publication')==='draft'?fixture.decisions.filter(x=>x.status==='draft'):fixture.decisions;
 else if(p==='/api/v1/assessment-candidates')data=[];
 else if(p==='/api/atlas')data=fixture.atlas;
 else if(p==='/api/admin/overview')data={worker:{stale:false,last_scheduled_run:'2026-12-13T09:15:00'},sources:{enabled:12,total:15,error:1},today:{articles:72,relevant:31,events:16,alerts:5},llm:{calls:24,enabled:false},job:{running:null,last:{name:'演示采集任务',ok:true,finished_at:'2026-12-13T09:15:00'}},push:{configured:false},last_runs:Array.from({length:12},(_,i)=>({started_at:`2026-12-${String(13-i).padStart(2,'0')}T08:30:00`,trigger:'schedule',status:i===3?'partial':'ok',new_articles:20+(i*7)%45,relevant:8+(i*3)%19,new_events:3+i%8,new_alerts:i%4,llm_calls:0}))};
 else if(p==='/api/v1/ask/chat'){const question=JSON.parse(init.body||'{}').question;data={kind:'research',answer:'以下内容仅用于展示文档式问答与来源面板的布局。正式研究需要核对现行法规、适用日期与官方原文。',keywords:['登记','主管部门'],topic_label:'演示研究',context:{},research:{country:'GHA',as_of:'2026-12-13 · 演示',points:[{text:'先明确业务性质与登记主体，再核对主管部门及申请材料。该段落为界面演示文字。',citations:['D1']}],warnings:['这是虚构的界面预览答复，不是法律或投资建议。'],gaps:[],evidence:[{citation:'D1',origin:'knowledge',source_type:'official',authority:'演示资料机构',reference:'DEMO-001',title:'投资登记申请资料说明（演示文件）',effective_from:null,effective_to:null,body:'用于演示引用、资料摘录和出处定位。未提供任何实际法规条文。',url:'https://example.com/demo-reference'}],catalog:null,source_links:[]}};}
 else throw Error('该功能未纳入离线样式预览：'+p);
 return new Response(JSON.stringify(data),{status:200,headers:{'Content-Type':'application/json'}});
};
document.addEventListener('click',e=>{const a=e.target.closest('a');if(!a)return;const href=a.getAttribute('href')||'';if(href.startsWith('/#/')){e.preventDefault();if(location.pathname.endsWith('console.html'))location.href='workbench.html'+href.slice(1);else location.hash=href.slice(1);}else if(href.startsWith('/admin/')){e.preventDefault();location.href='console.html'+(href.includes('#')?href.slice(href.indexOf('#')):'#/overview');}else if(href.startsWith('/')&&!href.startsWith('//')){e.preventDefault();alert('离线样式预览不连接生产服务。');}});
if(!location.hash)location.hash=location.pathname.endsWith('console.html')?'#/overview':'#/radar';
'''.replace('FIXTURE',json.dumps(fixture,ensure_ascii=False)).replace(r'\\/',r'\/')

mapping={}
for file in web.rglob('*.js'):
    relative=file.relative_to(web).as_posix();source=file.read_text()
    def module_ref(match):
        quote,spec=match.groups()
        if not spec.endswith('.js') or not spec.startswith(('.', '/')):return match.group(0)
        target=spec.lstrip('/') if spec.startswith('/') else posixpath.normpath(posixpath.join(posixpath.dirname(relative),spec))
        return quote+'@guard/'+target+quote
    source=re.sub(r"(['\"])([^'\"]+\.js)\1",module_ref,source)
    mapping['@guard/'+relative]='data:text/javascript;base64,'+base64.b64encode(source.encode()).decode()

for template,name in [('index.html','workbench.html'),('admin/index.html','console.html')]:
    html=(web/template).read_text()
    html=re.sub(r'<link rel="stylesheet" href="([^"]+)"\s*/?>',lambda m:'<style>'+ (web/m.group(1).lstrip('/')).read_text()+'</style>',html)
    html=re.sub(r'<script type="module" src="([^"]+)"></script>',lambda m:'<script type="module">import "@guard/'+m.group(1).lstrip('/')+'";</script>',html)
    boot='<script type="importmap">'+json.dumps({'imports':mapping})+'</script><script>'+mock.replace('</script','<\\/script')+'</script>'
    html=html.replace('</head>',boot+'</head>')
    html=html.replace('<body ', '<body data-preview="true" ')
    html=html.replace('<div class="app">','<div style="position:fixed;bottom:0;left:0;right:0;z-index:1000;background:#fff7da;border-top:1px solid #eddfa6;color:#806a2b;text-align:center;font:10px/24px sans-serif">本地样式预览 · 全部为演示数据 · 不连接生产服务</div><div class="app">',1)
    (output/name).write_text(html)
print('Offline application previews:',output/'workbench.html',output/'console.html')
