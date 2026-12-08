import { api, can, navigate, parseHash, renderAccount, startApp } from './core.js';
import { setNavigationCounts, updateNavigation } from './navigation.js';

export * from './core.js';

export async function refreshCounts() {
  const stats = await api('/stats').catch(() => null);
  if (stats) setNavigationCounts({ unread: stats.unread, pending: stats.pending });
  if (!can('analyst')) return;
  const results = await Promise.all([
    api('/v1/decisions?publication=draft&limit=100'),
    api('/v1/assessment-candidates?limit=100'),
  ]).catch(() => null);
  if (results) setNavigationCounts({ pending: results[0].filter((d) => !d.review || d.status === 'needs_review').length + results[1].length });
}

startApp({
  home: 'project-home',
  before: () => updateNavigation(parseHash().name),
  routes: {
    workspace: ['今日巡检', () => import('./views/workspace.js')],
    brief: ['早间简报', () => import('./views/brief.js')],
    'project-home': ['项目总览', () => import('./views/project-home.js')],
    monitor: ['项目风险监控', () => import('./views/monitor.js')],
    projects: ['我的项目', () => import('./views/projects.js')],
    decisions: ['研判记录', () => import('./views/decisions.js')],
    assess: ['发起研判', () => import('./views/assessment.js')],
    queue: ['关系核验工作台', () => import('./views/queue.js')],
    verify: ['关系核验工作台', () => import('./views/queue.js')],
    messages: ['消息', () => import('./views/messages.js')],
    events: ['风险事件库', () => import('./views/events.js')],
    follows: ['我的关注', () => import('./views/follows.js')],
    atlas: ['国别概览', () => import('./views/atlas.js'), 'Atlas'],
    'atlas-projects': ['在管项目敞口', () => import('./views/atlas.js'), 'Atlas'],
    'atlas-sources': ['信源覆盖', () => import('./views/atlas.js'), 'Atlas'],
    radar: ['机会总览', () => import('./views/radar.js'), 'Radar'],
    'radar-matches': ['项目匹配', () => import('./views/radar.js'), 'Radar'],
    'radar-procurement': ['招标采购', () => import('./views/radar.js'), 'Radar'],
    'radar-deadlines': ['截止日历', () => import('./views/radar.js'), 'Radar'],
    ask: ['对话', () => import('./views/research.js'), 'Ask'],
    'ask-intel': ['对话', () => import('./views/research.js'), 'Ask'],
  },
  after: refreshCounts,
  onReady() {
    renderAccount(document.getElementById('account'));
    document.getElementById('searchForm').addEventListener('submit', (e) => {
      e.preventDefault();
      navigate('events', { q: document.getElementById('globalSearch').value.trim() });
    });
  },
});
