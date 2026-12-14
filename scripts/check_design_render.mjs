// Exercise the actual view renderers with the offline fixtures. This checks
// rendering and evidence behavior, not browser layout or visual appearance.
import fs from 'node:fs/promises';
import path from 'node:path';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const base=path.resolve(path.dirname(new URL(import.meta.url).pathname),'..');
const documentHtml=await fs.readFile(path.join(base,'design-preview/workbench.html'),'utf8');
const scripts=[...documentHtml.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(x=>x[1]);
const mock=scripts.find(x=>x.includes('const fixture='));
const elementCache=new Map();
class Element {
  constructor(name='node'){this.name=name;this.innerHTML='';this.dataset={};this.children=[];this.hidden=false;this.isConnected=true;this.events={};this.style={};this.value='';this.classList={add(){},remove(){},toggle(){},contains(){return false;}};this.attributes={};}
  querySelector(selector){const key=this.name+'/'+selector;if(!elementCache.has(key)){const item=new Element(key);if(selector==='#filters'||selector==='#atlasFilters')item.q={value:'',addEventListener(){}};if(selector==='#askChatForm')item.elements={question:{value:'加纳投资登记如何核对？',focus(){},addEventListener(){}},use_model:{checked:false},use_web:{checked:false}};elementCache.set(key,item);}return elementCache.get(key);}
  querySelectorAll(selector){if(selector==='[data-preview]')return [...this.innerHTML.matchAll(/data-preview="(\d+)"/g)].map((m,i)=>{const key=this.name+'/preview/'+i;if(!elementCache.has(key)){const item=new Element(key);item.dataset.preview=m[1];elementCache.set(key,item);}return elementCache.get(key);});return [];}
  addEventListener(type,callback){this.events[type]=callback;}
  setAttribute(key,value){this.attributes[key]=value;}
  getAttribute(key){return this.attributes[key];}
  append(...items){this.children.push(...items);}
  replaceChildren(...items){this.children=items;}
  focus(){}
}
const document={body:new Element('body'),documentElement:new Element('html'),addEventListener(){},createElement:name=>new Element(name),querySelector:()=>null,querySelectorAll:()=>[],getElementById:name=>new Element(name)};
const context=vm.createContext({console,URL,URLSearchParams,Response,Request,Headers,AbortSignal,setTimeout,clearTimeout,Intl,Date,Map,Set,Promise,document,location:{href:'https://preview.invalid/workbench.html',pathname:'/workbench.html',hash:'#/radar'},localStorage:{getItem:()=>null,setItem(){}},window:{matchMedia:()=>({matches:true,addEventListener(){}}),addEventListener(){},dispatchEvent(){},scrollTo(){}},CustomEvent:class{},FormData:class{*[Symbol.iterator](){}},alert(){}});
vm.runInContext(mock,context);
context.fetch=context.window.fetch;
const modules=new Map();
async function moduleFor(name){
  name=path.posix.normalize(name);
  if(name==='/assets/app.js'||name==='/admin/admin.js')name='/assets/core.js';
  if(modules.has(name))return modules.get(name);
  const source=await fs.readFile(path.join(base,'web',name),'utf8');
  const module=new vm.SourceTextModule(source,{context,identifier:name,importModuleDynamically:async spec=>{const dep=await moduleFor(spec.startsWith('/')?spec:path.posix.join(path.posix.dirname(name),spec));if(dep.status==='unlinked')await dep.link(link);if(dep.status==='linked')await dep.evaluate();return dep;}});
  modules.set(name,module);return module;
}
async function link(spec,from){return moduleFor(spec.startsWith('/')?spec:path.posix.join(path.posix.dirname(from.identifier),spec));}
const core=await moduleFor('/assets/core.js');await core.link(link);await core.evaluate();
const fixture=vm.runInContext('fixture',context);
core.namespace.state.meta=fixture.meta;core.namespace.state.user={role:'admin'};
async function render(name,route,params={}){
  const mod=await moduleFor(name);if(mod.status==='unlinked')await mod.link(link);if(mod.status==='linked')await mod.evaluate();
  const root=new Element(route);root.dataset.route=route;
  await mod.namespace.render(root,params);return root;
}
const radar=await render('/assets/views/radar.js','radar');
assert(radar.innerHTML.includes('radar-database')&&radar.innerHTML.includes('radarInspector'));
const buttons=radar.querySelectorAll('[data-preview]');assert.equal(buttons.length,8);
await buttons[0].events.click();
assert(radar.querySelector('#radarInspector').innerHTML.includes('转为拟投项目'));
assert(radar.querySelector('#radarInspector').innerHTML.includes('虚构公告'));
assert(radar.querySelector('#radarInspector').innerHTML.includes('#/ask?q='));
const scoped=await render('/assets/views/radar.js','radar',{q:'供水',country:'GHA',page:'3'});
assert(scoped.innerHTML.includes('#/radar-procurement?country=GHA&amp;q='+encodeURIComponent('供水')));
assert(!scoped.innerHTML.includes('page=3'));
fixture.items[0].title='<img src=x onerror=alert(1)>';
const escaped=await render('/assets/views/radar.js','radar');
assert(escaped.innerHTML.includes('&lt;img src=x onerror=alert(1)&gt;'));
assert(!escaped.innerHTML.includes('<img src=x onerror='));
const projects=await render('/assets/views/projects.js','projects',{layout:'list'});
assert(projects.innerHTML.includes('#/radar?country=GHA&industry=infrastructure'));
await render('/assets/views/workspace.js','workspace');
const savedProjects=fixture.projects;
fixture.projects=[];
const start=await render('/assets/views/project-home.js','project-home');
assert(start.innerHTML.includes('#/projects?create=1') && start.innerHTML.includes('#/radar'));
core.namespace.state.user={role:'viewer'};
const readOnly=await render('/assets/views/project-home.js','project-home');
assert(!readOnly.innerHTML.includes('#/projects?create=1'));
core.namespace.state.user={role:'admin'};
fixture.projects=savedProjects;
const atlas=await render('/assets/views/atlas.js','atlas');assert.equal((atlas.innerHTML.match(/class="atlas-matrix-tile"/g)||[]).length,54);
const ask=await render('/assets/views/research.js','ask');const form=ask.querySelector('#askChatForm');
await form.events.submit({preventDefault(){}});
assert(ask.querySelector('#askEvidencePanel').innerHTML.includes('演示文件'));
const consoleRoot=await render('/admin/views/overview.js','overview');assert(consoleRoot.innerHTML.includes('console-bars'));
console.log('PASS: six real view renderers, eight Radar rows, inline evidence, escaped untrusted title, 54-country matrix, Ask evidence and measured Console chart.');
