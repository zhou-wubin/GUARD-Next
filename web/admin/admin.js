// 后台管理台入口：信源、采集、模型、推送、账号。只有运营和管理员能进来（服务端也会校验）。
import { can, html, mount, parseHash } from '/assets/core.js';
import { updateNavigation } from '/assets/navigation.js';

export * from '/assets/core.js';

const routes = {
  overview: ['概览', () => import('./views/overview.js')],
  sources: ['信源管理', () => import('./views/sources.js')],
  tasks: ['采集与任务', () => import('./views/tasks.js')],
  articles: ['采集文章', () => import('./views/articles.js')],
  usage: ['费用与用量', () => import('./views/usage.js')],
  llm: ['大模型配置', () => import('./views/llm.js')],
  taxonomy: ['标签体系', () => import('./views/taxonomy.js')],
  rules: ['业务规则参数', () => import('./views/rules.js')],
  knowledge: ['专业知识库', () => import('./views/knowledge.js')],
  push: ['推送渠道', () => import('./views/push.js')],
  catalog: ['数据目录与审核', () => import('./views/catalog.js')],
  quality: ['数据质量', () => import('./views/quality.js')],
  audit: ['操作日志', () => import('./views/audit.js')],
  content: ['内容运营', () => import('./views/content.js')],
  'client-services': ['客户服务', () => import('./views/client-services.js')],
  entitlements: ['产品权益', () => import('./views/entitlements.js')],
  memberships: ['原会员兼容', () => import('./views/memberships.js')],
  users: ['用户与权限', () => import('./views/users.js')],
  integrations: ['应用接入', () => import('./views/integrations.js')],
};

const sections = {
  overview: [['overview', '运行概览']],
  data: [['sources', '信源管理'], ['content', '内容运营'], ['tasks', '采集与任务'], ['articles', '采集文章'], ['push', '推送渠道']],
  strategy: [['rules', '业务规则'], ['taxonomy', '标签词典'], ['llm', '模型配置'], ['usage', '费用与用量'], ['knowledge', '专业知识库']],
  governance: [['quality', '数据质量'], ['catalog', '数据目录与审核'], ['audit', '操作日志']],
  customers: [['client-services', '客户服务'], ['entitlements', '产品权益'], ['memberships', '原会员兼容']],
  accounts: [['users', '用户与权限'], ['integrations', '应用接入']],
};

export function updateAdminNavigation() {
  const { name } = parseHash();
  const section = Object.keys(sections).find((key) => sections[key].some(([route]) => route === name));
  const links = sections[section].filter(([route]) => Object.hasOwn(routes, route));
  updateNavigation(name, links[0][0]);
  const nav = document.getElementById('subnav');
  nav.hidden = links.length < 2;
  if (nav.hidden || nav.dataset.active === name) return;
  nav.dataset.active = name;
  mount(nav, html`${links.map(([route, label]) =>
    html`<a href="#/${route}" class="${name === route ? 'active' : ''}" aria-current="${name === route ? 'page' : 'false'}">${label}</a>`)}`);
}

export function registerOperations(target) {
  if (!can('operator')) return;
  const restricted = ['users','memberships','entitlements','integrations','knowledge'];
  for (const [key, [title, load]] of Object.entries(routes)) {
    if (restricted.includes(key) && !can('admin')) {
      delete routes[key];
      continue;
    }
    target[key] = [title, load, 'Console'];
  }
}
