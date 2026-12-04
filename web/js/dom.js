import { relative } from './format.js';
import { statuses } from './state.js';

/** DOM 查詢、建立與共用小元件。 */
export const $ = (selector) => document.querySelector(selector);

export function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

export function badge(status) {
  const [label, tone] = statuses[status] || ['? 狀態未知', ''];
  return el('span', label, `badge ${tone}`);
}

export function fact(label, value) {
  const node = el('div', undefined, 'fact');
  node.append(el('span', label), el('strong', value ?? '未知'));
  return node;
}

export function metric(label, value, percent) {
  const box = el('div', undefined, 'metric');
  const line = el('div', undefined, 'metric-label');
  line.append(el('span', label), el('span', value));
  box.append(line);
  if (Number.isFinite(percent)) {
    const bar = el('progress');
    bar.max = 100;
    bar.value = Math.min(100, Math.max(0, percent));
    bar.setAttribute('aria-label', label);
    box.append(bar);
  }
  return box;
}

export function countdown(value, zero) {
  const span = el('span');
  span.dataset.countdown = value;
  span.dataset.zero = zero || '即將';
  span.textContent = relative(value, span.dataset.zero);
  return span;
}

export function tickCountdowns() {
  for (const node of document.querySelectorAll('[data-countdown]'))
    node.textContent = relative(node.dataset.countdown, node.dataset.zero);
}
