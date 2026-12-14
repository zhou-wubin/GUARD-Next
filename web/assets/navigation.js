import { can, html, mount } from './core.js';

const modules = [
  {key:'workspace',label:'工作台',name:'Workspace',icon:'M4 4h6v7H4zM14 4h6v4h-6zM4 15h6v5H4zM14 12h6v8h-6z',links:[{route:'workspace',label:'今日待办'},{route:'brief',label:'早间简报'},{route:'messages',label:'消息',counter:'unread'},{route:'follows',label:'我的关注'}]},
  { key: 'projects', label: '项目管理', name: 'Projects', icon: 'M9 12l2 2 4-4M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z',
    links: [
      { route: 'project-home', label: '项目总览' }, { route: 'monitor', label: '项目巡检与风险' }, { route: 'brief', label: '早间简报' },
      { route: 'queue', label: '关系核验工作台', minimum: 'analyst', counter: 'pending' },
      { route: 'messages', label: '消息', counter: 'unread' },
    ] },
  { key: 'atlas', label: '国别洞察', name: 'Atlas', icon: 'M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18', circle: true,
    links: [{ route: 'atlas', label: '国别概览' }, { route: 'atlas-projects', label: '在管项目敞口' },
      { route: 'atlas-sources', label: '信源覆盖' }] },
  { key: 'radar', label: '机会雷达', name: 'Radar', icon: 'M12 3a9 9 0 1 0 9 9M12 7a5 5 0 1 0 5 5M12 12l8-8M12 12h.01',
    links: [{ route: 'radar', label: '机会总览' }, { route: 'radar-matches', label: '项目匹配' },
      { route: 'radar-procurement', label: '招标采购' }, { route: 'radar-deadlines', label: '截止日历' }] },
  { key: 'admin', label: '运营后台', name: 'Console', icon: 'M4 5h16v12H4zM8 21h8M12 17v4M8 9h.01M12 9h4M8 13h.01M12 13h4',
    minimum: 'operator', base: '/admin/', links: [
      { route: 'overview', label: '运行概览' }, { route: 'sources', label: '数据运营' },
      { route: 'rules', label: '策略与模型' }, { route: 'quality', label: '质量与审计' },
      { route: 'client-services', label: '客户与组织' },
    ] },
];
modules[1].links=modules[1].links.filter(x=>!['brief','messages'].includes(x.route));
modules.push({key:'ask',label:'证据问答',name:'Ask',icon:'M4 4h16v13h-6l-3 4v-4H4z',links:[{route:'ask',label:'提问与查证'}]});
const watch=modules[1];
const dataLinks = [
  { route: 'events', label: '风险事件库' }, { route: 'projects', label: '项目台账' },
  { route: 'follows', label: '我的关注' },
];
const alias = { verify: 'queue', assess: 'queue', decisions: 'queue', 'ask-intel': 'ask' };
const sectionIcons = {
  workspace: 'M4 4h6v7H4zM14 4h6v4h-6zM4 15h6v5H4zM14 12h6v8h-6z',
  brief: 'M12 3v2M5 7l1.5 1.5M19 7l-1.5 1.5M7 16a5 5 0 0 1 10 0M4 20h16',
  'project-home': 'M3 21h18M5 21V8l7-5 7 5v13M9 21v-6h6v6',
  monitor: 'M3 12h4l3-7 4 14 3-7h4',
  projects: 'M3 21h18M5 21V8l7-5 7 5v13M9 21v-6h6v6',
  follows: 'M12 17.3l-6.2 3.6 1.6-7L2 9.2l7.1-.6L12 2l2.9 6.6 7.1.6-5.4 4.7 1.6 7z',
  messages: 'M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8M10 20a2 2 0 0 0 4 0',
  queue: 'M9 12l2 2 4-4M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z',
  atlas: 'M3 12h18M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18Zm0 0a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18',
  events: 'M4 6h16M4 12h16M4 18h10',
  radar: 'M12 3a9 9 0 1 0 9 9M12 7a5 5 0 1 0 5 5M12 12l8-8',
  'radar-matches': 'M4 5h6v6H4zM14 13h6v6h-6zM10 8h4a3 3 0 0 1 3 3v2M7 11v2a3 3 0 0 0 3 3h4',
  'atlas-projects': 'M3 21h18M5 21V8l7-5 7 5v13M9 21v-6h6v6',
  'atlas-sources': 'M5 19h.01M5 12a7 7 0 0 1 7 7M5 5a14 14 0 0 1 14 14',
  'radar-procurement': 'M6 3h9l3 3v15H6zM9 10h6m-6 4h6m-6 4h4',
  'radar-deadlines': 'M4 6h16v14H4zM8 3v5m8-5v5M4 10h16',
  overview: 'M4 4h6v7H4zM14 4h6v4h-6zM4 15h6v5H4zM14 12h6v8h-6z',
  sources: 'M5 19h.01M5 12a7 7 0 0 1 7 7M5 5a14 14 0 0 1 14 14',
  rules: 'M6 4v16m6-16v16m6-16v16M3 9h6m0 6h6m0-7h6',
  quality: 'M5 4h14v16H5zM8 12l3 3 5-5',
  'client-services': 'M12 11a3 3 0 1 0 0-6a3 3 0 0 0 0 6ZM5 20v-2a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v2',
  push: 'M12 11a3 3 0 1 0 0-6a3 3 0 0 0 0 6ZM5 20v-2a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v2',
};
let counts = {};
const narrow = window.matchMedia('(max-width: 760px)');

export function setNavigationCounts(values) {
  counts = { ...counts, ...values };
  document.querySelectorAll('[data-nav-count]').forEach((element) => {
    const value = counts[element.dataset.navCount];
    element.hidden = !value;
    element.textContent = value > 99 ? '99+' : value || '';
  });
}

function primaryLink(item, active) {
  const href = item.base || '/#/' + item.links[0].route;
  return html`<a class="module-link ${active ? 'active' : ''}" href="${href}" title="${item.label}"
    data-section="${item.key}" aria-current="${active ? 'location' : 'false'}">
    <span class="module-icon"><svg viewBox="0 0 24 24" aria-hidden="true">
      ${item.circle ? html`<circle cx="12" cy="12" r="9"/>` : ''}<path d="${item.icon}"/>
    </svg></span>
    <span class="module-label"><strong>${item.label}</strong><span>${item.name}</span></span>
  </a>`;
}

function childLinks(item, selected, current) {
  const base = item.base || '/';
  return item.links.filter((link) => !link.minimum || can(link.minimum)).map(({ route, label, counter }) => {
    const active = route === selected;
    const aria = !active ? 'false' : route === current ? 'page' : 'location';
    return html`<a class="section-link ${active ? 'active' : ''}" href="${base}#/${route}" aria-current="${aria}">
      <svg class="section-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${sectionIcons[route]}"/></svg><span>${label}</span>
      ${counter ? html`<span class="nav-count" data-nav-count="${counter}" hidden></span>` : ''}
    </a>`;
  });
}

export function updateNavigation(route, adminSection) {
  const selected = adminSection || alias[route] || route;
  const isAsk = selected === 'ask';
  document.body.dataset.module = selected.startsWith('atlas')?'atlas':selected;
  const active = modules.find((item) => item.links.some((link) => link.route === selected)) || watch;
  const groups = [active];
  if (active === watch) groups.push({ caption: 'Data · 数据', links: dataLinks });
  const items = modules.filter((item) => !item.minimum || can(item.minimum));
  const primary = document.getElementById('moduleNavigation');
  const picker = document.getElementById('modulePicker');
  const primaryModules = document.getElementById('primaryModules');
  const secondary = document.getElementById('mobileSections');
  const context = document.getElementById('moduleContext');
  const brand = document.getElementById('railModuleContext');
  document.body.classList.toggle('ask-page', isAsk);
  context.textContent = active?.label || '';
  function placeModules() {
    const topbar = narrow.matches;
    const target = topbar ? picker : primary.parentElement;
    const focused = document.activeElement;
    const moved = primaryModules.parentElement !== target;
    if (moved) target.append(primaryModules);
    picker.hidden = !topbar;
    picker.open = false;
    if (topbar && primaryModules.contains(focused)) picker.querySelector('summary').focus();
    if (!topbar && moved && focused === picker.querySelector('summary')) {
      (primaryModules.querySelector('a.active') || primaryModules.querySelector('a'))?.focus();
    }
  }
  placeModules();
  if (!picker.dataset.bound) {
    picker.dataset.bound = 'true';
    narrow.addEventListener('change', placeModules);
    document.addEventListener('click', (event) => {
      if (picker.open && (!picker.contains(event.target) || event.target.closest('#primaryModules a'))) picker.open = false;
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && picker.open) {
        picker.open = false;
        picker.querySelector('summary').focus();
      }
    });
  }

  // Reuse the links when filters or a detail page change within the same section.
  const key = [active?.key, selected, route === selected, ...items.map((item) => item.key)].join(':');
  if (primary.dataset.navigation === key) return;
  primary.dataset.navigation = key;
  brand.hidden = false;
  if (active) mount(brand, html`<span>${active.name}</span><strong>${active.label}</strong>`);
  const focused = document.activeElement;
  const containers = [primary, secondary, primaryModules];
  const focusContainer = containers.find((element) => element.contains(focused));
  const focusedHref = focused?.getAttribute('href');
  mount(primary, html`<div class="section-groups">${groups.map((group) => html`
    <div class="section-list" role="group" aria-label="${group.caption || group.label}">
      ${group.caption ? html`<span class="section-caption">${group.caption}</span>` : ''}${childLinks(group, selected, route)}
    </div>`)}</div>`);
  mount(primaryModules, html`${items.map((item) => primaryLink(item, item === active))}`);
  secondary.hidden = isAsk;
  secondary.dataset.module = active?.key || '';
  mount(secondary, html`${groups.map((group) => childLinks(group, selected, route))}`);
  const currentMobile = secondary.querySelector('.active');
  if (currentMobile) secondary.scrollLeft = Math.max(0, currentMobile.offsetLeft - secondary.offsetLeft - 16);
  setNavigationCounts(counts);
  if (focusContainer && focusedHref) {
    [...focusContainer.querySelectorAll('a')].find((link) => link.getAttribute('href') === focusedHref)
      ?.focus({ preventScroll: true });
  }
}
