import { $, badge, countdown, el } from './dom.js';
import { clock, date, shortVersion } from './format.js';

/** 全局唯讀總覽；最近結果只取本機已索引任務，避免暗示有遠端歷史。 */

/**
 * 重繪全局節點摘要與本機最近結果。
 * @param {import('./types.js').StatusSnapshot} snapshot
 * @param {import('./types.js').TaskSummary[]} tasks
 * @returns {void}
 */
export function renderOverview(snapshot, tasks) {
  const summary = $('#overview-summary');
  const rows = $('#overview-rows');
  if (!summary || !rows) return;
  const peers = Object.entries(snapshot?.peers || {});
  const states = peers.map(([peer, node]) => ({ peer, node, state: peerState(node) }));
  const online = states.filter(({ state }) => state.kind === 'online').length;
  const failed = states.filter(({ state }) => state.kind === 'failed').length;
  const pending = states.filter(({ state }) => state.kind === 'pending').length;
  const maintenance = states.filter(({ state }) => state.kind === 'maintenance').length;
  const accepting = states.filter(
    ({ node, state }) => state.kind === 'online' && node.data?.admission?.accepting,
  ).length;
  const running = states.filter(
    ({ node, state }) => state.kind === 'online' && node.data?.active_task?.task_id,
  ).length;
  summary.replaceChildren(
    ...[
      ['已設定節點', peers.length],
      ['正常', online],
      ['異常', failed],
      ['等待', pending],
      ['維護', maintenance],
      ['可接單', accepting],
      ['執行中', running],
      ['本機任務', tasks.length],
    ].map(([label, value]) => {
      const item = el('div', undefined, 'overview-summary-item');
      item.append(el('span', label), el('strong', String(value)));
      return item;
    }),
  );
  rows.replaceChildren();
  renderRecent(tasks);
  if (!peers.length) {
    const row = el('tr');
    const cell = el(
      'td',
      '未設定遠端節點；在 config/dashboard.toml 加入 peers，或啟動時使用 --peer。',
      'muted',
    );
    cell.colSpan = 6;
    row.append(cell);
    rows.append(row);
    return;
  }
  for (const { peer, node, state } of states) {
    const data = node.data;
    const row = el('tr');
    const name = el('td');
    name.dataset.label = '節點';
    name.append(el('strong', peer));
    const status = el('td');
    status.dataset.label = '狀態';
    const statusValue = el('div');
    statusValue.append(el('span', state.label, `badge ${state.tone}`));
    if (node.next_check_at) statusValue.append(el('span', ' · '), countdown(node.next_check_at));
    status.append(statusValue);
    const report = el('td');
    report.dataset.label = '最後回報';
    const reportValue = el('div');
    reportValue.append(
      el('div', node.last_success ? date(node.last_success) : '尚未成功回報'),
      el('div', node.checked_at ? `本次 ${clock(node.checked_at)}` : '尚未排定取樣', 'muted'),
    );
    report.append(reportValue);
    const availability = el('td');
    availability.dataset.label = '名額／接單';
    const availabilityValue = el('div');
    availabilityValue.append(
      el('div', availabilityLabel(data, state.kind !== 'online')),
      el('div', availabilityDetail(data), 'muted'),
    );
    availability.append(availabilityValue);
    const active = el('td');
    active.dataset.label = '執行中任務';
    const activeId = data?.active_task?.task_id;
    active.append(
      el(
        'div',
        activeId && state.kind !== 'online'
          ? `${activeId}（最後讀值）`
          : activeId || (state.kind === 'online' ? '無' : '未知'),
      ),
    );
    const version = el('td');
    version.dataset.label = '版本';
    version.append(el('div', versionLine(data?.worker_version)));
    row.append(name, status, report, availability, active, version);
    rows.append(row);
  }
  renderRecent(tasks);
}

function renderRecent(tasks) {
  const container = $('#overview-recent');
  const count = $('#overview-recent-count');
  if (!container || !count) return;
  const recent = [...tasks]
    .sort((a, b) => new Date(b.recorded_at || 0) - new Date(a.recorded_at || 0))
    .slice(0, 5);
  count.textContent = `最近 ${recent.length} 筆 · 共 ${tasks.length} 筆`;
  container.replaceChildren();
  if (!recent.length) {
    container.append(el('p', '尚無本機索引結果。', 'muted'));
    return;
  }
  for (const task of recent) {
    const row = el('div', undefined, 'recent-result');
    const title = el('div', undefined, 'recent-title');
    title.append(el('strong', task.case || task.kind), badge(task.status));
    row.append(
      title,
      el(
        'div',
        `節點 ${task.node || '未記錄'} · ${clock(task.recorded_at)} · ${task.id.slice(0, 8)}`,
        'muted',
      ),
    );
    container.append(row);
  }
}

function peerState(node) {
  if (node.state === 'maintenance') {
    return {
      label: node.maintenance_until ? `維護中（至 ${date(node.maintenance_until)}）` : '維護中',
      tone: 'wait',
      kind: 'maintenance',
    };
  }
  if (!node.checked_at) return { label: '等待首次取樣', tone: 'wait', kind: 'pending' };
  if (node.checking) return { label: '取樣中', tone: 'wait', kind: 'pending' };
  if (node.state !== 'online')
    return {
      label: `取樣失敗${node.failures ? `（連續 ${node.failures} 次）` : ''}`,
      tone: 'bad',
      kind: 'failed',
    };
  if (node.last_success && Date.now() - new Date(node.last_success) > 30000)
    return { label: '資料過期', tone: 'wait', kind: 'failed' };
  return { label: '正常', tone: 'good', kind: 'online' };
}

function availabilityLabel(data, stale) {
  if (!data) return '未知';
  if (stale) return '未知（最後讀值）';
  return data.admission?.accepting ? '可接單' : '暫停接單';
}

function availabilityDetail(data) {
  if (!data) return '尚未取得診斷';
  const reason = data.admission?.reason;
  return `${data.available ?? '—'} 名額${reason ? ` · ${reason}` : ''}`;
}

function versionLine(version) {
  if (!version?.commit) return '未回報';
  const protocol = version.protocol_version ? ` · 協定 ${version.protocol_version}` : '';
  return `${shortVersion(version)}${protocol}`;
}
