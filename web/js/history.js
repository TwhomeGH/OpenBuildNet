import { get } from './api.js';
import { $, badge, el, fact } from './dom.js';
import { date, size } from './format.js';

/** 設備頁的 worker 派工歷史與用量；資料由 worker 的 history 契約提供。 */

const cache = new Map();
const CACHE_MS = 15000;

/**
 * 載入並渲染本機 macOS 建構歷史與每個 peer 的累計統計。
 *
 * @param {import('./types.js').StatusSnapshot|null} snapshot
 * @param {import('./types.js').TaskSummary[]} tasks 本機任務索引。
 * @param {boolean} [force] 是否略過前端短快取。
 * @returns {Promise<void>}
 */
export async function renderHistoryView(snapshot, tasks, force = false) {
  const container = $('#history-list');
  if (!container) return;
  const local = localBuilds(tasks);
  const localPanel = renderLocalBuilds(local);
  const peers = Object.keys(snapshot?.peers || {});
  const features = snapshot?.server?.features || [];
  if (!features.includes('history')) {
    container.replaceChildren(
      localPanel,
      el(
        'p',
        '目前 dashboard 啟動的是舊版程式，尚未提供 worker history；本機 macOS 歷史仍可查看。請執行 OpenBuildNet: Restart dashboard 後重新載入。',
        'callout',
      ),
    );
    return;
  }
  if (!peers.length) {
    container.replaceChildren(
      localPanel,
      el('p', '未設定遠端節點；沒有可查詢的 worker 派工歷史。', 'callout'),
    );
    return;
  }
  container.replaceChildren(localPanel, el('p', '正在讀取 worker 歷史…', 'muted'));
  const entries = await Promise.all(
    peers.map(async (peer) => {
      const cached = cache.get(peer);
      if (!force && cached && Date.now() - cached.at < CACHE_MS) return { peer, ...cached };
      try {
        const data = await get(`/api/peers/${encodeURI(peer)}/history?limit=20`);
        const entry = { data, error: null, at: Date.now() };
        cache.set(peer, entry);
        return { peer, ...entry };
      } catch (error) {
        const entry = { data: null, error: error.message, at: Date.now() };
        cache.set(peer, entry);
        return { peer, ...entry };
      }
    }),
  );
  container.replaceChildren(
    localPanel,
    ...entries.map((entry) => renderPeer(snapshot.peers?.[entry.peer], entry)),
  );
}

function localBuilds(tasks) {
  return (tasks || []).filter((task) => task.kind === 'ios.ipa' && task.node === 'build-macos');
}

function renderLocalBuilds(tasks) {
  const panel = el('section', undefined, 'panel history-panel history-local');
  const heading = el('div', undefined, 'panel-heading');
  heading.append(el('h2', '本機 macOS 建構歷史'), el('span', 'data/runs/macos-probe · 本機保留', 'muted'));
  panel.append(heading);
  if (!tasks.length) {
    panel.append(el('p', '本機尚未保存 macOS 建構結果。', 'muted'));
    return panel;
  }
  const statuses = tasks.reduce((counts, task) => {
    counts[task.status] = (counts[task.status] || 0) + 1;
    return counts;
  }, {});
  const durations = tasks.map((task) => task.duration).filter((value) => typeof value === 'number');
  const summary = el('div', undefined, 'history-summary');
  for (const [label, value] of [
    ['任務總數', tasks.length],
    ['成功', statuses.succeeded || 0],
    ['失敗', statuses.failed || 0],
    ['逾時', statuses.timed_out || 0],
    ['p50 耗時', duration(percentile(durations, 0.5))],
    ['p95 耗時', duration(percentile(durations, 0.95))],
    ['耗時樣本', `${durations.length}/${tasks.length}`],
    ['輸入', size(sumBytes(tasks, 'input_bytes'))],
    ['產物', size(sumBytes(tasks, 'artifact_bytes'))],
    ['日誌', size(sumBytes(tasks, 'log_bytes'))],
  ]) {
    summary.append(fact(label, value));
  }
  panel.append(summary);
  const list = el('div', undefined, 'history-items');
  for (const task of tasks.slice(0, 10)) list.append(renderLocalItem(task));
  panel.append(list);
  panel.append(
    el(
      'p',
      '這是本機保存的 macOS 建構結果，不是遠端 worker 的 history 帳本；舊結果可能沒有耗時或 bytes。',
      'muted',
    ),
  );
  return panel;
}

function renderLocalItem(task) {
  const row = el('div', undefined, 'history-item');
  const head = el('div', undefined, 'history-item-head');
  head.append(el('strong', task.id), badge(task.status));
  row.append(
    head,
    el(
      'span',
      `${date(task.recorded_at)} · ${duration(task.duration)} · 輸入 ${size(task.input_bytes)} · 產物 ${size(task.artifact_bytes)}`,
      'muted',
    ),
  );
  if (task.case) row.append(el('small', task.case, 'muted'));
  return row;
}

function sumBytes(tasks, key) {
  return tasks.reduce((total, task) => total + (typeof task[key] === 'number' ? task[key] : 0), 0);
}

function percentile(values, fraction) {
  if (!values.length) return null;
  const ordered = [...values].sort((a, b) => a - b);
  const index = Math.max(0, Math.min(ordered.length - 1, Math.ceil(ordered.length * fraction) - 1));
  return ordered[index];
}

function renderPeer(node, entry) {
  const panel = el('section', undefined, 'panel history-panel');
  const heading = el('div', undefined, 'panel-heading');
  const title = el('h2', entry.peer);
  heading.append(title);
  if (entry.error) {
    panel.append(heading, el('p', entry.error, 'callout'));
    return panel;
  }
  const data = entry.data;
  const coverage = [];
  if (data.legacy) coverage.push(`${data.legacy} 筆 legacy`);
  if (data.truncated) coverage.push('已依保留上限截斷');
  if (data.oldest_retained_at) coverage.push(`保留自 ${date(data.oldest_retained_at)}`);
  heading.append(el('span', coverage.join(' · ') || '保留範圍內完整', 'muted'));
  panel.append(heading);
  if (node?.state === 'maintenance') {
    panel.append(el('p', '此節點目前維護中；以下為上次可查詢的歷史。', 'muted'));
  }
  if (data.active_task?.task_id) {
    panel.append(el('p', `執行中：${data.active_task.task_id}`, 'muted'));
  }
  const summary = el('div', undefined, 'history-summary');
  for (const [label, value] of [
    ['任務總數', data.total],
    ['成功', data.succeeded],
    ['失敗', data.failed],
    ['逾時', data.timed_out],
    ['最近 24 小時', data.last_24h],
    ['最近 7 天', data.last_7d],
    ['p50 耗時', duration(data.duration_p50_seconds)],
    ['p95 耗時', duration(data.duration_p95_seconds)],
    ['輸入', size(data.input_bytes)],
    ['產物', size(data.artifact_bytes)],
    ['日誌', size(data.log_bytes)],
  ]) {
    summary.append(fact(label, value));
  }
  panel.append(summary);
  if (!data.items?.length) {
    panel.append(el('p', '保留範圍內沒有已完成任務。', 'muted'));
  } else {
    const list = el('div', undefined, 'history-items');
    for (const item of data.items) list.append(renderItem(item));
    panel.append(list);
  }
  panel.append(
    el(
      'p',
      '數值只涵蓋 worker 目前保留的帳本；legacy 缺少精確耗時與 bytes，不能視為完整總量。',
      'muted',
    ),
  );
  return panel;
}

function renderItem(item) {
  const row = el('div', undefined, 'history-item');
  const head = el('div', undefined, 'history-item-head');
  head.append(el('strong', item.task_id), badge(item.status));
  const when = item.ended_at || item.recorded_at;
  row.append(
    head,
    el(
      'span',
      `${date(when)} · ${duration(item.duration_seconds)} · 輸入 ${size(item.input_bytes)} · 產物 ${size(item.artifact_bytes)}`,
      'muted',
    ),
  );
  if (item.legacy) row.append(el('small', 'legacy：由舊結果回填，缺少精確欄位', 'muted'));
  if (item.error || item.cleanup_error) {
    row.append(el('p', [item.error, item.cleanup_error].filter(Boolean).join(' · '), 'callout'));
  }
  return row;
}

function duration(value) {
  return typeof value === 'number' ? `${value.toFixed(1)} 秒` : '未知';
}
