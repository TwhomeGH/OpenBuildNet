import { relative } from './format.js';
import { statuses } from './state.js';

/** DOM 查詢、建立與共用小元件。 */

/**
 * @param {string} selector CSS selector。
 * @returns {Element|null}
 */
export const $ = (selector) => document.querySelector(selector);

/**
 * @param {string} tag
 * @param {string|number|null} [text]
 * @param {string} [className]
 * @returns {HTMLElement}
 */
export function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

/**
 * @param {string} status 任務狀態。
 * @returns {HTMLElement}
 */
export function badge(status) {
  const [label, tone] = statuses[status] || ['? 狀態未知', ''];
  return el('span', label, `badge ${tone}`);
}

/**
 * @param {string} label
 * @param {unknown} value
 * @returns {HTMLElement}
 */
export function fact(label, value) {
  const node = el('div', undefined, 'fact');
  node.append(el('span', label), el('strong', value ?? '未知'));
  return node;
}

/**
 * @param {string} label
 * @param {string} value
 * @param {number} [percent]
 * @returns {HTMLElement}
 */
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

/**
 * @param {string|null|undefined} value
 * @param {string} [zero]
 * @returns {HTMLSpanElement}
 */
export function countdown(value, zero) {
  const span = el('span');
  span.dataset.countdown = value;
  span.dataset.zero = zero || '即將';
  span.textContent = relative(value, span.dataset.zero);
  return span;
}

/** 更新畫面上所有倒數。 */
export function tickCountdowns() {
  for (const node of document.querySelectorAll('[data-countdown]'))
    node.textContent = relative(node.dataset.countdown, node.dataset.zero);
}
