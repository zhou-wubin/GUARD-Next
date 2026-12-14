// GUARD 前端公共核心：接口、安全模板、通用组件、账号菜单、主题、路由。Guard Watch（前台）和 Guard Console（管理台）共用。
// 爬虫内容不可信，所有插值都经过 html`` 转义；只有 raw() 包裹的片段原样输出。

export const state = { meta: null, user: null };

// ---------------------------------------------------------------- 接口
export async function api(path, opts = {}) {
  const init = { ...opts, headers: { 'Content-Type': 'application/json', 'X-QS': '1', ...(opts.headers || {}) } };
  if (init.body && typeof init.body !== 'string') init.body = JSON.stringify(init.body);
  const res = await fetch('/api' + path, init);
  if (res.status === 401 && !path.startsWith('/auth/login')) {
    location.href = '/login?next=' + encodeURIComponent(location.pathname + location.hash);
    throw new Error('请先登录');
  }
  if (!res.ok) {
    let detail = null;
    try { detail = (await res.json()).detail; } catch { /* 非 JSON */ }
    // 校验错误是数组，把第一条的字段和原因显示出来，别一律写成"提交的内容不完整"
    const first = Array.isArray(detail) ? detail[0] : null;
    const msg = typeof detail === 'string' ? detail
      : detail?.message || (first?.msg ? `${first.msg}${first.loc ? `（${first.loc.join('.')}）` : ''}` : '提交的内容不完整')
    const err = new Error(msg);
    err.detail = detail; err.status = res.status;
    throw err;
  }
  return res.status === 204 ? null : res.json();
}

// ---------------------------------------------------------------- 权限
const ROLE_RANK = { viewer: 1, analyst: 2, operator: 3, admin: 4 };
export const can = (role) => (ROLE_RANK[state.user?.role] || 0) >= ROLE_RANK[role];

// ---------------------------------------------------------------- 安全模板
class Raw { constructor(s) { this.s = s; } toString() { return this.s; } }
export const raw = (s) => new Raw(s);
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const fmt = (v) => (v instanceof Raw ? v.s : Array.isArray(v) ? v.map(fmt).join('') : v === false || v == null ? '' : esc(v));
export function html(strings, ...vals) {
  return raw(strings.reduce((acc, s, i) => acc + s + (i < vals.length ? fmt(vals[i]) : ''), ''));
}
export const mount = (el, tpl) => { el.innerHTML = tpl.s; return el; };
// 外部链接只放行 http(s)，挡住信源里混进来的 javascript: 等协议
export const safeUrl = (u) => (/^https?:\/\//i.test(u || '') ? u : '#');

// ---------------------------------------------------------------- 字典
export const zh = (group, key) => (state.meta?.[group]?.[key]?.zh ?? state.meta?.[group]?.[key] ?? key ?? '');
export const country = (iso) => state.meta?.countries?.[iso] || iso || '—';
export const industry = (key) => state.meta?.industries?.[key]?.zh || key || '—';
export const segment = (ind, seg) => state.meta?.industries?.[ind]?.segments?.[seg] || seg || '';
export const options = (map, selected, { blank } = {}) => html`${blank !== undefined ? html`<option value="">${blank}</option>` : ''}${Object.entries(map || {}).map(([k, v]) => html`<option value="${k}" ${k === selected ? raw('selected') : ''}>${typeof v === 'object' ? v.zh : v}</option>`)}`;

// ---------------------------------------------------------------- 小组件
export const badge = (text, variant = '') => html`<span class="badge ${variant}">${text}</span>`;
const TIER_VARIANT = { direct_verified: 'red', pending: 'amber', indirect: 'blue', weak: '', rejected: '' };
const SEV_VARIANT = { high: 'red', medium: 'amber', watch: 'blue' };
const ALERT_VARIANT = { strong: 'red', watch: 'blue', weak: '', opportunity: 'opp' };
export const tierBadge = (t) => badge(zh('tiers', t), TIER_VARIANT[t]);
export const tierVariant = (t) => TIER_VARIANT[t] || '';
export const sevBadge = (s, kind) => (kind === 'opportunity' ? badge('机会信号', 'opp') : badge(zh('severity', s), SEV_VARIANT[s]));
export const alertBadge = (k) => badge(zh('alert_kinds', k), ALERT_VARIANT[k]);
export const alertVariant = (k) => ALERT_VARIANT[k] || '';
export function dataBadge(status) {
  if (status === 'verified_sample') return badge('已核验样例', 'verified');
  if (status === 'prototype_demo') return badge('演示数据', 'demo');
  return '';
}
export const evidenceBadge = (lvl) => badge(zh('evidence_levels', lvl), lvl === 'fact' ? 'brand' : '');
export const freshBadge = (f) => (f === 'history' ? badge('历史背景', '') : '');

export function fmtDate(iso, withTime = false) {
  if (!iso) return '—';
  const d = new Date(iso.length <= 10 ? iso + 'T00:00:00' : iso + (iso.endsWith('Z') ? '' : 'Z'));
  if (Number.isNaN(d.getTime())) return iso;
  const p = (n) => String(n).padStart(2, '0');
  const date = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  return withTime ? `${date} ${p(d.getHours())}:${p(d.getMinutes())}` : date;
}

export function empty(title, desc, action) {
  return html`<div class="empty"><h3>${title}</h3><p>${desc}</p>${action ? html`<a class="btn" href="${action.href}">${action.label}</a>` : ''}</div>`;
}

let toastTimer;
export function toast(msg, kind = '') {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.className = 'toast ' + kind;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, kind === 'error' ? 6000 : 3500);
}

// ---------------------------------------------------------------- 抽屉
const drawer = () => document.getElementById('drawer');
const backdrop = () => document.getElementById('drawerBackdrop');
let lastFocus = null;
export function openDrawer(title, body, { foot, subtitle } = {}) {
  lastFocus = document.activeElement;
  mount(drawer(), html`
    <div class="drawer-head"><div><h2>${title}</h2>${subtitle ? html`<div class="badges" style="margin-top:6px">${subtitle}</div>` : ''}</div>
      <button class="btn ghost sm close" type="button" data-close aria-label="关闭">✕</button></div>
    <div class="drawer-body">${body}</div>
    ${foot ? html`<div class="drawer-foot">${foot}</div>` : ''}`);
  drawer().hidden = false;
  backdrop().hidden = false;
  drawer().querySelector('[data-close]').focus();
  return drawer();
}
export function closeDrawer() {
  drawer().hidden = true;
  backdrop().hidden = true;
  lastFocus?.focus?.();
}
document.addEventListener('click', (e) => {
  if (e.target.closest('[data-close]') || e.target === backdrop()) closeDrawer();
});
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !drawer().hidden) closeDrawer(); });

// ---------------------------------------------------------------- 账号菜单
function changePassword() {
  const el = openDrawer('修改密码', html`<form class="form" id="pwdForm">
      <label class="field"><span>原密码</span><input type="password" name="old_password" autocomplete="current-password" required /></label>
      <label class="field"><span>新密码（至少 8 位）</span><input type="password" name="new_password" autocomplete="new-password" minlength="8" required /></label>
      <label class="field"><span>再输一次新密码</span><input type="password" name="confirm" autocomplete="new-password" required /></label>
      <p class="form-error" id="pwdError" hidden></p></form>`,
  { foot: html`<button class="btn" type="button" data-close>取消</button><button class="btn primary" type="submit" form="pwdForm">保存</button>` });
  el.querySelector('#pwdForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    const box = el.querySelector('#pwdError');
    if (f.new_password !== f.confirm) { box.textContent = '两次输入的新密码不一致'; box.hidden = false; return; }
    try {
      await api('/auth/password', { method: 'POST', body: { old_password: f.old_password, new_password: f.new_password } });
      toast('密码已修改，其他设备上的登录已失效');
      closeDrawer();
    } catch (err) { box.textContent = err.message; box.hidden = false; }
  });
}

// ---------------------------------------------------------------- 主题：默认深色（GUARD 品牌色），可切浅色，按浏览器记住
const THEME_KEY = 'guard-next-theme';
export const currentTheme = () => document.documentElement.dataset.theme || 'dark';
export function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem(THEME_KEY, theme); } catch { /* 隐私模式下存不了，只影响本次 */ }
  window.dispatchEvent(new CustomEvent('themechange', { detail: theme }));
}

export function renderAccount(el, { switchLink } = {}) {
  const u = state.user;
  const themeLabel = () => (currentTheme() === 'light' ? '切换到深色' : '切换到浅色');
  mount(el, html`<details class="account">
    <summary><span class="avatar">${(u.display_name || u.username).slice(0, 1)}</span><span class="label">${u.display_name || u.username}</span></summary>
    <div class="account-menu">
      <div class="account-head"><b>${u.display_name || u.username}</b><span class="muted small">${u.username} · ${u.role_zh}</span></div>
      <a href="/about">公开门户</a>
      <a href="/member">个人工作台</a>
      ${can('operator') && !document.body.classList.contains('admin') ? html`<a href="/admin/#/client-services">客户服务队列</a>` : ''}
      ${document.body.classList.contains('admin') ? html`<a href="/#/workspace">团队工作台</a>` : ''}
      ${switchLink ? html`<a href="${switchLink.href}">${switchLink.label}</a>` : ''}
      <button type="button" data-act="theme">${themeLabel()}</button>
      <button type="button" data-act="password">修改密码</button>
      <button type="button" data-act="logout">退出登录</button>
    </div></details>`);
  el.querySelector('[data-act=theme]').addEventListener('click', (e) => {
    setTheme(currentTheme() === 'light' ? 'dark' : 'light');
    e.currentTarget.textContent = themeLabel();
  });
  el.querySelector('[data-act=password]').addEventListener('click', () => { el.querySelector('details').open = false; changePassword(); });
  el.querySelector('[data-act=logout]').addEventListener('click', async () => {
    await api('/auth/logout', { method: 'POST' });
    location.href = '/login';
  });
}

// ---------------------------------------------------------------- 路由
let ROUTES = {};
let HOME = '';
let afterRender = null;
let beforeRender = null;

export function parseHash() {
  const [path, query = ''] = location.hash.replace(/^#\/?/, '').split('?');
  return { name: Object.hasOwn(ROUTES, path) ? path : HOME, params: Object.fromEntries(new URLSearchParams(query)) };
}

export function navigate(name, params = {}) {
  const q = new URLSearchParams(params).toString();
  const next = `#/${name}${q ? '?' + q : ''}`;
  if (location.hash === next) render(); // 地址没变时 hashchange 不触发，手动刷新
  else location.hash = next;
}

const MODULE_ZH = { Watch: '项目巡检', Atlas: '国别洞察', Radar: '机会雷达', Console: '管理工作台' };

function showModule(module) {
  document.title = `${document.getElementById('crumb').textContent} · GUARD ${module}`;
  const ctx = document.querySelector('.context b');
  if (ctx) ctx.textContent = `Guard ${module}`;
  const scope = document.querySelector('.scope .module');
  if (scope) mount(scope, html`${module}<em>${MODULE_ZH[module] || ''}</em>`);
  document.querySelectorAll('.modules [data-module]').forEach((m) => m.classList.toggle('current', m.dataset.module === module));
}

let renderSeq = 0;
let previousRoute;
export async function render() {
  const { name, params } = parseHash();
  const [title, loader, module = document.body.classList.contains('admin') ? 'Console' : 'Watch'] = ROUTES[name];
  const seq = ++renderSeq;
  const currentRoute = { name, page: params.page, list: params.list };
  if (previousRoute && (previousRoute.name !== name || previousRoute.page !== params.page || previousRoute.list !== params.list)) {
    window.scrollTo(0, 0);
  }
  previousRoute = currentRoute;
  if (!drawer().hidden) { drawer().hidden = true; backdrop().hidden = true; } // 换页时收起抽屉
  document.getElementById('crumb').textContent = title;
  showModule(module);
  document.querySelectorAll('[data-route]').forEach((a) => a.classList.toggle('active', a.dataset.route === name));
  beforeRender?.();
  const root = document.getElementById('view');
  if (!root.dataset.route || root.dataset.route !== name) mount(root, html`<div class="loading">加载中…</div>`);
  root.dataset.route = name;
  try {
    const view = await loader();
    if (seq !== renderSeq) return;
    await view.render(root, params);
  } catch (err) {
    if (seq !== renderSeq) return;
    mount(root, html`<div class="card">${empty('页面加载失败', err.message || String(err))}</div>`);
    console.error(err);
  }
  afterRender?.();
}

export async function startApp({ routes, home, onReady, after, before }) {
  ROUTES = routes;
  HOME = home;
  afterRender = after;
  beforeRender = before;
  [state.user, state.meta] = await Promise.all([api('/auth/me'), api('/meta')]);
  onReady?.();
  window.addEventListener('hashchange', render);
  render();
}
