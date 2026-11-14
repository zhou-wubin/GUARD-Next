// 公共柱状图（费用与用量、国别洞察共用）。按 dataviz 规范：柱宽 ≤24px、顶端 4px 圆角、堆叠段间 2px 底色间隙、
// 发丝级网格线、悬停提示（值在前、名称在后，用 textContent 写入）；调用方负责给每张图配数据表。
import { fmtDate, html } from './core.js';

const SVG = 'http://www.w3.org/2000/svg';
let resizeHandler = null;

// 窗口尺寸变化时重画；同一时间只保留当前页面的一个监听
export function redrawOnResize(draw) {
  if (resizeHandler) window.removeEventListener('resize', resizeHandler);
  let timer;
  resizeHandler = () => { clearTimeout(timer); timer = setTimeout(draw, 150); };
  window.addEventListener('resize', resizeHandler);
}

// 纵轴固定 4 格。计数类数据（integer）每格必须是整数，不能出现 1.25 篇这种刻度
const NICE_INT = [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10];
function niceMax(max, integer = false) {
  if (max <= 0) return integer ? 4 : 1;
  if (integer) {
    const raw = Math.ceil(max / 4);
    const pow = 10 ** Math.floor(Math.log10(raw));
    const whole = (v) => Math.abs(v - Math.round(v)) < 1e-9; // 1.2 × 10 这类浮点乘法要容差判断
    return 4 * Math.round(pow * NICE_INT.find((m) => m * pow >= raw && whole(m * pow)));
  }
  const pow = 10 ** Math.floor(Math.log10(max));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * pow / 4).find((s) => s * 4 >= max) || pow * 10 / 4;
  return step * 4;
}

function el(tag, attrs = {}, parent = null) {
  const node = document.createElementNS(SVG, tag);
  Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, v));
  parent?.appendChild(node);
  return node;
}

// 顶端 4px 圆角、底部直角的柱子
function topRounded(x, y, w, h, r = 4) {
  r = Math.min(r, h, w / 2);
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}

export function columnChart(box, days, series, {
  format = (v) => String(v), labelMax = true, tick = (d) => d.day.slice(5), tipTitle = (d) => fmtDate(d.day),
  integer = false,
} = {}) {
  box.replaceChildren();
  const width = Math.max(box.clientWidth, 320);
  const height = 220;
  const m = { top: 18, right: 8, bottom: 24, left: 48 };
  const plotW = width - m.left - m.right;
  const plotH = height - m.top - m.bottom;
  const totals = days.map((d) => series.reduce((s, x) => s + (d[x.key] || 0), 0));
  const yMax = niceMax(Math.max(...totals), integer);
  const y = (v) => m.top + plotH - (v / yMax) * plotH;
  const band = plotW / days.length;
  const barW = Math.min(24, Math.max(3, band * 0.68));

  const svg = el('svg', { width, height, viewBox: `0 0 ${width} ${height}`, role: 'img', class: 'viz-svg' }, box);
  for (let i = 0; i <= 4; i += 1) {
    const v = (yMax / 4) * i;
    const yy = Math.round(y(v)) + 0.5;
    el('line', { x1: m.left, x2: width - m.right, y1: yy, y2: yy, class: 'viz-grid' }, svg);
    const t = el('text', { x: m.left - 6, y: yy + 4, class: 'viz-tick', 'text-anchor': 'end' }, svg);
    t.textContent = format(v);
  }
  const step = Math.ceil(days.length / Math.max(2, Math.floor(plotW / 64)));
  days.forEach((d, i) => {
    const last = days.length - 1;
    if (i !== last && (i % step || last - i < step)) return; // 末尾日期总显示，太挤的前一个让位
    const t = el('text', { x: m.left + band * i + band / 2, y: height - 6, class: 'viz-tick', 'text-anchor': 'middle' }, svg);
    t.textContent = tick(d);
  });

  const tip = document.createElement('div');
  tip.className = 'viz-tip';
  tip.hidden = true;
  box.appendChild(tip);
  const maxIndex = totals.indexOf(Math.max(...totals));

  days.forEach((d, i) => {
    const cx = m.left + band * i + band / 2;
    const g = el('g', { class: 'viz-col' }, svg);
    el('rect', { x: m.left + band * i, y: m.top, width: band, height: plotH, class: 'viz-hover-band' }, g);
    let base = m.top + plotH;
    const drawn = series.map((s) => ({ s, v: d[s.key] || 0 })).filter((x) => x.v > 0);
    drawn.forEach(({ s, v }, k) => {
      const h = (v / yMax) * plotH;
      const gap = k > 0 ? 2 : 0; // 堆叠段之间 2px 底色间隙
      const top = base - h;
      const segH = Math.max(h - gap, 1);
      if (k === drawn.length - 1) el('path', { d: topRounded(cx - barW / 2, top, barW, segH), class: `viz-mark ${s.cls}` }, g);
      else el('rect', { x: cx - barW / 2, y: top, width: barW, height: segH, class: `viz-mark ${s.cls}` }, g);
      base = top;
    });
    if (labelMax && i === maxIndex && totals[i] > 0) { // 只标最高的那根，其余交给坐标轴、悬停和数据表
      const t = el('text', { x: cx, y: y(totals[i]) - 5, class: 'viz-label', 'text-anchor': 'middle' }, svg);
      t.textContent = format(totals[i]);
    }
    const hit = el('rect', { x: m.left + band * i, y: m.top, width: band, height: plotH, class: 'viz-hit', tabindex: 0,
      'aria-label': `${d.day} ${series.map((s) => `${s.label} ${format(d[s.key] || 0)}`).join('，')}` }, g);
    const show = () => {
      g.classList.add('active');
      tip.replaceChildren();
      const head = document.createElement('div');
      head.className = 'viz-tip-head';
      head.textContent = tipTitle(d);
      tip.appendChild(head);
      [...series].reverse().forEach((s) => {
        const row = document.createElement('div');
        row.className = 'viz-tip-row';
        const key = document.createElement('i');
        key.className = `viz-key ${s.cls}`;
        const val = document.createElement('b');
        val.textContent = format(d[s.key] || 0);
        const name = document.createElement('span');
        name.textContent = s.label;
        row.append(key, val, name);
        tip.appendChild(row);
      });
      tip.hidden = false;
      const above = y(totals[i]) - tip.offsetHeight - 10;
      if (above >= 0) { // 柱顶上方放得下就放上方，否则放到柱子旁边，不遮住柱子
        tip.style.left = `${Math.min(Math.max(cx - tip.offsetWidth / 2, 0), width - tip.offsetWidth)}px`;
        tip.style.top = `${above}px`;
      } else {
        const right = cx + barW / 2 + 8;
        tip.style.left = `${right + tip.offsetWidth <= width ? right : Math.max(cx - barW / 2 - 8 - tip.offsetWidth, 0)}px`;
        tip.style.top = `${m.top}px`;
      }
    };
    const hide = () => { g.classList.remove('active'); tip.hidden = true; };
    hit.addEventListener('pointerenter', show);
    hit.addEventListener('focus', show);
    hit.addEventListener('pointerleave', hide);
    hit.addEventListener('blur', hide);
  });
}

export function legend(series) {
  return html`<div class="viz-legend">${series.map((s) => html`<span><i class="viz-key box ${s.cls}"></i>${s.label}</span>`)}</div>`;
}
