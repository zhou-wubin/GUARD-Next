"""Apply V3.3 on the actual release tree; validate every anchor before writing.

No database, account, credential, network or service changes are performed here.
Run against an isolated copy of the release, then run the release's test suite.
"""
from pathlib import Path
import sys

root = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1])
pending = {}


def change(name, old, new):
    text = pending.get(name, (root / name).read_text())
    if text.count(old) != 1:
        raise SystemExit(f'Unexpected release version: {name}, anchor count {text.count(old)}')
    pending[name] = text.replace(old, new, 1)


# Radar: port the reviewed search slice without replacing the release backend.
change('qianshao/services/insights.py', 'scope: str = "all", view: str = "all") -> dict:',
       'scope: str = "all", view: str = "all", q: str | None = None) -> dict:')
change('qianshao/services/insights.py', '    def deadline_key(d: dict) -> int:', '''    needle = (q or "").strip().casefold()
    if needle:
        scored = [(ev, m, d) for ev, m, d in scored if needle in " ".join(
            str(value or "") for value in (ev.title, ev.summary, d.get("issuer"),
                                          d.get("amount"), d.get("stage"))
        ).casefold()]

    def deadline_key(d: dict) -> int:''')
change('qianshao/api/routes.py', '          view: Literal["all", "procurement", "deadlines"] = "all",\n          session: Session = DB):',
       '          view: Literal["all", "procurement", "deadlines"] = "all",\n          q: str | None = Query(None, max_length=200),\n          session: Session = DB):')
change('qianshao/api/routes.py', 'stage=stage, scope=scope, view=view)', 'stage=stage, scope=scope, view=view, q=q)')

# The new Radar file is supplied separately with this upgrade script.
radar_path = root / 'web/assets/views/radar-v33.js'
if not radar_path.is_file():
    raise SystemExit('Missing radar-v33.js; install the complete upgrade package.')
pending['web/assets/views/radar.js'] = radar_path.read_text()

# Customer procurement: retain V3.2 navigation, parameters, snapshots and handlers.
change('web/assets/member.js', 'function resetPage(){', '''function noticeTable(items){
  const wrap=node('div','guard-table-scroll');wrap.tabIndex=0;wrap.setAttribute('role','region');wrap.setAttribute('aria-label','采购检索结果');
  const table=node('table','guard-data-table'),head=node('thead'),tr=node('tr');
  for(const label of ['公告 / 机构','国家 / 类别','阶段','截止日期','跟进']){const th=node('th','',label);th.scope='col';tr.append(th);}head.append(tr);
  const body=node('tbody');for(const item of items){const tr=node('tr'),title=node('td');title.append(button(item.title,()=>openNotice(item.id),'title-button'),node('p','coverage-note',item.issuer||'机构未披露'),node('p','coverage-note',item.reference||'编号未披露'));
    const market=node('td');market.append(node('span','',item.country_name),node('p','coverage-note',item.category_name));
    const due=node('td');due.append(node('span','',item.deadline||'待核实'),node('p','coverage-note',item.days_remaining==null?'请核对原公告时区':item.days_remaining<0?'日期已过':item.days_remaining===0?'日期为今天':`剩 ${item.days_remaining} 天`));
    const action=node('td');action.append(button(item.follow?'查看跟进':'核验与收藏',()=>openNotice(item.id)));
    tr.append(title,market,node('td','',item.stage_name),due,action);body.append(tr);
  }table.append(head,body);wrap.append(table);return wrap;
}
function resetPage(){''')
change('web/assets/member.js', '}else container.append(...rows.map(row));',
       "}else if(view==='notices'&&rows.length)container.append(noticeTable(rows));else container.append(...rows.map(row));")

# Projects: same private objects and editing endpoints, stage view and six tabs.
change('web/assets/project-desk.js', 'let metaPromise;', '''const projectStages={investigating:'前期考察',bidding:'投标准备',contracting:'签约筹备',construction:'建设实施',operating:'运营维护',archived:'已归档'};
let projectLayout='board';
let metaPromise;''')
change('web/assets/project-desk.js', "      const grid=node('div','directory-grid');for(const p of view==='overview'?data.items.slice(0,3):data.items)grid.append(card(p,open));root.append(grid);", '''      const grid=node('div',view==='projects'&&projectLayout==='board'?'guard-project-board':'directory-grid');
      if(view==='projects'){
        const controls=node('div','workspace-quick');controls.setAttribute('role','group');controls.setAttribute('aria-label','项目视图');
        for(const [layout,label]of [['board','阶段看板'],['list','项目列表']]){const b=btn(label,()=>{projectLayout=layout;renderProjectDesk(root,access,{view,open});});b.setAttribute('aria-pressed',String(projectLayout===layout));controls.append(b);}root.append(controls);
      }
      if(view==='projects'&&projectLayout==='board'){
        for(const [stage,label]of Object.entries(projectStages)){const projects=data.items.filter(p=>p.stage===stage),col=node('section','guard-project-column');col.append(node('h3','',`${label} · ${projects.length}`));for(const p of projects)col.append(card(p,open));if(!projects.length)col.append(node('p','coverage-note','暂无项目'));grid.append(col);}
      }else for(const p of view==='overview'?data.items.slice(0,3):data.items)grid.append(card(p,open));root.append(grid);''')
change('web/assets/project-desk.js', "[['profile','概况与依赖'],['notices','关联采购'],['checks','巡检与行动'],['context','动态与研究']]",
       "[['profile','概况'],['notices','依赖与资源'],['checks','风险与巡检'],['context','研判与服务'],['actions','计划与行动'],['activity','活动记录']]")
change('web/assets/project-desk.js', "  if(p.services.length){profile.append", '''  const actionsPanel=panels[4][2];actionsPanel.append(node('h3','','计划与行动'),node('p','coverage-note','行动与巡检共用同一记录；完成时填写处理结果。'));
  if(p.can_edit)actionsPanel.append(btn('新增行动',()=>checkForm(p,{},()=>open('projects/'+p.id)),'button'));
  for(const item of p.checks.filter(c=>c.status!=='done')){const row=checkCard(item,open);if(p.can_edit)row.append(btn('更新行动',()=>checkForm(p,item,()=>open('projects/'+p.id))));actionsPanel.append(row);}
  if(!p.checks.some(c=>c.status!=='done'))actionsPanel.append(node('p','coverage-note','暂无未完成行动。'));
  const activity=panels[5][2];activity.append(node('h3','','已有记录的时间线'),node('p','coverage-note','展示项目创建、当前记录更新和公告保存时间；不代表完整历史审计。'));
  const history=[{at:p.created_at,text:'创建项目资料'},{at:p.updated_at,text:'最近更新项目资料'},...p.notices.map(n=>({at:n.snapshot_at,text:'保存采购快照：'+n.title})),...p.checks.map(c=>({at:c.updated_at,text:'巡检：'+c.title+' · '+c.status_name}))].filter(x=>x.at).sort((a,b)=>new Date(b.at)-new Date(a.at));
  for(const item of history)activity.append(node('p','guard-timeline-item',dateText(item.at)+' · '+item.text));
  // Keep dependencies and procurement together; move actual nodes, preserving handlers.
  const dependencyTitle=[...profile.querySelectorAll('h3')].find(h=>h.textContent==='关键依赖');
  if(dependencyTitle){const nodes=[];let current=dependencyTitle;while(current&&!(current!==dependencyTitle&&current.tagName==='H3')){nodes.push(current);current=current.nextSibling;}notices.prepend(...nodes);}
  if(p.services.length){profile.append''')

# Workspace: private, dated tasks, without changing entitlements or billing.
change('qianshao/api/workspace.py', 'from ..models import ClientPreference,ClientProject,',
       'from ..models import ClientProjectCheck,ClientPreference,ClientProject,')
change('qianshao/api/workspace.py', '    def count(model,*conditions):', '''    tasks=session.execute(select(ClientProjectCheck,ClientProject.name).join(
        ClientProject,ClientProject.id==ClientProjectCheck.project_id).where(
        ClientProject.user_id==user.id,ClientProject.stage!='archived',
        ClientProjectCheck.status!='done').order_by(
        ClientProjectCheck.due_date.is_(None),ClientProjectCheck.due_date,
        ClientProjectCheck.id.desc()).limit(8)).all()
    def count(model,*conditions):''')
change('qianshao/api/workspace.py', "        'notices':notices,'notice_total':notice_total,'due_soon':due_soon,", '''        'notices':notices,'notice_total':notice_total,'due_soon':due_soon,
        'as_of':utcnow().isoformat()+'Z',
        'tasks':[{'id':t.id,'title':t.title,'project_id':t.project_id,'project_name':name,
                  'due_date':t.due_date.isoformat() if t.due_date else None,'action':t.action}
                 for t,name in tasks],''')
change('web/assets/workspace-home.js', "grid.append(news,notices);root.append(grid);", '''const taskPanel=node('section','member-chart');taskPanel.append(node('h3','','今天要推进'),node('p','coverage-note','按计划日期排列的未完成行动 · '+dateText(data.as_of)));
  for(const task of data.tasks||[]){const row=node('article','workspace-feed-item');row.append(action(task.title,()=>open('projects/'+task.project_id),'text-link'),node('p','coverage-note',task.project_name+' · '+(task.due_date||'计划日期待补充')));if(task.action)row.append(node('p','',task.action));taskPanel.append(row);}
  if(!data.tasks?.length)taskPanel.append(node('p','coverage-note','暂无待办。可以直接检索采购、阅读研究，或登记下一步行动。'));
  taskPanel.append(action('查看项目与行动 →',()=>open('projects')));grid.classList.add('guard-workspace-columns');grid.append(news,taskPanel,notices);root.append(grid);''')

# Six modules on the staff rail; customer/staff API separation is retained.
change('web/assets/navigation.js', "const modules = [", '''const modules = [
  {key:'workspace',label:'工作台',name:'Workspace',icon:'M4 4h6v7H4zM14 4h6v4h-6zM4 15h6v5H4zM14 12h6v8h-6z',links:[{route:'workspace',label:'今日待办'},{route:'brief',label:'早间简报'},{route:'messages',label:'消息',counter:'unread'},{route:'follows',label:'我的关注'}]},''')
change('web/assets/navigation.js', "{ key: 'watch', label: '项目巡检', name: 'Watch'", "{ key: 'projects', label: '项目管理', name: 'Projects'")
change('web/assets/navigation.js', "name: 'Operations'", "name: 'Console'")
change('web/assets/navigation.js', 'const [watch] = modules;', '''modules[1].links=modules[1].links.filter(x=>!['brief','messages'].includes(x.route));
modules.push({key:'ask',label:'证据问答',name:'Ask',icon:'M4 4h16v13h-6l-3 4v-4H4z',links:[{route:'ask',label:'提问与查证'}]});
const watch=modules[1];''')
change('web/assets/navigation.js', "workspace: 'brief', ", '')
change('web/assets/navigation.js', "const active = isAsk ? null : modules.find((item) => item.links.some((link) => link.route === selected)) || watch;",
       "const active = modules.find((item) => item.links.some((link) => link.route === selected)) || watch;")

# Ask: keep the original reply, and expose its evidence in a separate pane.
change('web/assets/views/research.js', 'mount(root, html`<section class="ask-chat"',
       'mount(root, html`<div class="guard-ask-layout"><section class="ask-chat"')
change('web/assets/views/research.js', '  </section>`);\n  const form', '''  </section><aside class="guard-evidence-pane" aria-label="回答依据"><h2>依据与出处</h2><div id="askEvidencePanel"><p class="muted">提出问题后，在这里核对当前答复的资料、日期与原文。</p></div></aside></div>`);
  const form''')
change('web/assets/views/research.js', '    mount(log, transcript());', '''    mount(log, transcript());
    const latest=conversation.at(-1)?.data;
    const evidence=root.querySelector('#askEvidencePanel');
    if(latest?.research)mount(evidence,html`${latest.research.evidence.length?latest.research.evidence.map(sourceCard):html`<p class="muted">当前答复没有可引用的资料片段。</p>`}${latest.research.catalog?catalogCard(latest.research.catalog):''}`);
    else if(latest?.intel)mount(evidence,html`${latest.intel.evidence.length?evidenceList(latest.intel.evidence):html`<p class="muted">当前范围没有可引用的记录。</p>`}`);
    else mount(evidence,html`<p class="muted">${pending?'正在查找依据…':'提出问题后，在这里核对资料与原文。'}</p>`);''')

# Console: operational shortcuts from measured data; no invented indicators.
change('web/assets/views/atlas.js', '  else if (params.c) await renderCountry(root, params.c.toUpperCase(), days);', '''  else if (params.c) {
    await renderCountry(root, params.c.toUpperCase(), days);
    const content=document.createElement('div');
    while(root.firstChild)content.append(root.firstChild);
    mount(root,html`<div class="guard-atlas-terminal"><nav class="card guard-atlas-directory" aria-label="国家研究目录"><h2>国家研究目录</h2>
      ${Object.entries(state.meta.countries).sort((a,b)=>a[1].localeCompare(b[1],'zh')).map(([iso,name])=>html`<a href="#/atlas?c=${iso}&days=${days}" aria-current="${iso===params.c.toUpperCase()?'page':'false'}">${name}</a>`)}</nav><section data-atlas-content></section></div>`);
    root.querySelector('[data-atlas-content]').append(content);
  }''')
change('web/admin/views/overview.js', '<h1>概览</h1>', '<h1>数据工厂</h1>')
change('web/admin/views/overview.js', '    <div class="grid-2">', '''    <section class="guard-console-flow" aria-label="数据处理与复核">
      <a class="card" href="#/sources"><b>01 信源采集</b><p>${o.sources.enabled} 个启用 · ${o.sources.error} 个异常</p></a>
      <a class="card" href="#/quality"><b>02 质量复核</b><p>查看待核数据与规则命中</p></a>
      <a class="card" href="#/content"><b>03 内容发布</b><p>核对来源、范围与发布状态</p></a>
      <a class="card" href="#/audit"><b>04 操作审计</b><p>回顾操作记录与变更</p></a>
    </section>
    <div class="grid-2">''')

# Styles and theme controls are additive. Do not replace the release's HTML.
change('qianshao/api/pages.py', "    return HTMLResponse(html,headers=headers)", '''    html=html.replace('</head>','<link rel="stylesheet" href="/assets/v33.css"></head>')
    html=html.replace('</body>','<script type="module" src="/assets/v33-theme.js"></script></body>')
    return HTMLResponse(html,headers=headers)''')
for name in ['web/index.html','web/admin/index.html']:
    change(name, '</head>', '<link rel="stylesheet" href="/assets/v33.css" /></head>')
    change(name, '</body>', '<script type="module" src="/assets/v33-theme.js"></script></body>')

for name, text in pending.items():
    (root/name).write_text(text)
print('V3.3 applied:',len(pending),'files; database and service configuration untouched.')
