"""Add staff views on a release copy after upgrade_v33.py."""
from pathlib import Path
import sys

root=Path(sys.argv[1] if len(sys.argv)>1 else Path(__file__).resolve().parents[1])
pending={}
def change(name,old,new):
    text=pending.get(name,(root/name).read_text())
    if text.count(old)!=1:raise SystemExit('Unexpected staff release: '+name)
    pending[name]=text.replace(old,new,1)

change('web/assets/app.js',"  home: 'project-home',","  home: 'workspace',")
change('web/assets/views/workspace.js',"      ${decisionList(recent, { showEmpty: false })}</section>` : ''}`);", '''      ${decisionList(recent, { showEmpty: false })}</section>` : ''}`);
  const columns=root.querySelector('.work-columns');
  if(staff)columns.classList.add('guard-staff-columns');
  const history=root.querySelector('.work-recent');
  if(history)columns.append(history);
  else{const panel=document.createElement('section');panel.className='card flat';mount(panel,html`<div class="work-panel-head"><h2>资料与记录</h2></div><p class="muted">当前暂无其他近期研判。</p><div class="actions"><a class="btn sm" href="#/atlas">研究国家</a><a class="btn sm" href="#/radar">查找机会</a><a class="btn sm" href="#/ask">提出问题</a></div>`);columns.append(panel);}''')
change('web/assets/views/projects.js', '  const size = 9;', "  const board=params.layout!=='list';\n  const size = board?Math.max(1,projects.length):9;")
change('web/assets/views/projects.js', '    ${visible.length ? html`<div class="cards">', '''    <div class="guard-radar-viewbar" role="group" aria-label="团队项目视图"><button class="btn sm" type="button" data-layout="board" aria-pressed="${board}">状态看板</button><button class="btn sm" type="button" data-layout="list" aria-pressed="${!board}">项目列表</button></div>
    ${visible.length ? html`<div class="cards">''')
change('web/assets/views/projects.js', "  root.querySelector('#newBtn')?.addEventListener", '''  if(board&&visible.length){const container=root.querySelector('.cards'),cards=[...container.children];container.className='guard-team-board';
    for(const [status,label]of Object.entries(STATUS)){const col=document.createElement('section');col.className='guard-project-column';const matched=visible.map((p,i)=>p.status===status?cards[i]:null).filter(Boolean);const title=document.createElement('h2');title.textContent=label+' · '+matched.length;col.append(title,...matched);if(!matched.length){const empty=document.createElement('p');empty.className='muted small';empty.textContent='暂无项目';col.append(empty);}container.append(col);}}
  root.querySelectorAll('[data-layout]').forEach(button=>button.addEventListener('click',()=>{const next={...params,layout:button.dataset.layout};delete next.page;navigate('projects',next);}));
  root.querySelector('#newBtn')?.addEventListener''')
for name,text in pending.items():(root/name).write_text(text)
print('Staff workspace and project views applied.')
