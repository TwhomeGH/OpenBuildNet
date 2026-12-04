import { get } from './api.js';
import { $, badge, el, fact } from './dom.js';
import { date } from './format.js';
import { state } from './state.js';

/** 任務列表、選擇與詳情。 */

/**
 * 依目前搜尋與篩選條件重繪任務列表。
 * @returns {void}
 */
export function renderList() {
  const query = $('#search').value.trim().toLowerCase(),
    filter = $('#filter').value;
  const tasks = state.tasks.filter(
    (t) =>
      (filter === 'all' || t.status === filter) &&
      `${t.id} ${t.kind} ${t.case || ''} ${t.node}`.toLowerCase().includes(query),
  );
  $('#count').textContent = `${tasks.length} 筆`;
  const list = $('#task-list');
  list.replaceChildren();
  if (!tasks.length) list.append(el('div', '沒有符合條件的任務。', 'empty'));
  for (const task of tasks) {
    const row = el('button', undefined, `task ${task.id === state.selected ? 'selected' : ''}`);
    row.setAttribute('aria-pressed', task.id === state.selected ? 'true' : 'false');
    const title = el('div', undefined, 'task-title');
    title.append(el('span', task.case || task.kind), badge(task.status));
    row.append(
      title,
      el(
        'div',
        `${task.kind} · ${task.node} · ${task.duration == null ? '耗時未記錄' : task.duration + ' 秒'}`,
        'task-meta',
      ),
      el('div', task.id, 'task-id'),
    );
    row.addEventListener('click', () => selectTask(task.id));
    list.append(row);
  }
}

/**
 * 讀取並顯示單一任務詳情。
 * @param {string} id 任務 ID。
 * @returns {Promise<void>}
 */
export async function selectTask(id) {
  state.selected = id;
  renderList();
  try {
    const detail = await get(`/api/tasks/${id}`);
    if (state.selected !== id) return;
    state.detail = detail;
    renderDetail(detail);
  } catch (error) {
    $('#detail').replaceChildren(el('div', error.message, 'empty'));
  }
}

/**
 * 把任務詳情渲染到右側面板。
 * @param {import('./types.js').TaskDetail} task
 * @returns {void}
 */
export function renderDetail(task) {
  const panel = $('#detail');
  panel.replaceChildren();
  const head = el('div', undefined, 'detail-head');
  head.append(el('h2', task.case || task.kind), badge(task.status));
  panel.append(head, el('div', task.id, 'detail-id'));
  const facts = el('div', undefined, 'facts');
  facts.append(
    fact('執行節點', task.node),
    fact('退出碼', task.exit_code),
    fact('驗收紀錄', task.acceptance === 'recorded' ? '已收錄（詳見品質報告）' : '未記錄'),
    fact('人工觀看', '尚未記錄'),
  );
  panel.append(facts);
  if (task.status === 'failed' && task.acceptance === 'recorded')
    panel.append(el('p', '這筆執行失敗也收錄於驗收紀錄；可能是預期反例，請核對案例與退出碼。', 'callout'));
  const purpose = {
    'clip.render25d': '靜圖經子像素取景運鏡，逐幀編碼為影片；未生成新角色或動作。',
    'clip.encode': '將既有影格序列編碼為影片，並檢查解碼後規格。',
    'qa.frame': '核對圖片來源雜湊、解碼尺寸與預期尺寸。',
    'qa.sequence': '檢查序列尺寸、幀數、相鄰差值、空白幀與黑邊。',
  };
  panel.append(
    el('h3', '這筆任務做了什麼'),
    el('p', purpose[task.kind] || '舊紀錄未包含用途說明，請查看原始結果與日誌。', 'muted'),
  );
  if (task.files.video) {
    const video = el('video');
    video.controls = true;
    video.preload = 'metadata';
    video.src = task.files.video;
    panel.append(video);
  } else panel.append(el('p', '此紀錄沒有可直接預覽的影片；可下載原始產物。', 'muted'));
  const downloads = el('div', undefined, 'downloads');
  for (const [key, label] of Object.entries({
    video: '成片 MP4',
    artifact: '原始產物',
    log: '完整日誌',
    result: '執行結果',
    clip: '成片報告',
    qa: '品質報告',
  }))
    if (task.files[key]) {
      const link = el('a', label);
      link.href = task.files[key];
      link.setAttribute('download', '');
      downloads.append(link);
    }
  panel.append(downloads);
  if (task.error || task.cleanup_error)
    panel.append(el('p', [task.error, task.cleanup_error].filter(Boolean).join('\n'), 'callout'));
  if (Object.keys(task.report || {}).length) {
    panel.append(el('h3', '產物與品質'));
    const report = el('pre', JSON.stringify(task.qa || task.report, null, 2));
    panel.append(report);
  }
  panel.append(
    el('h3', '執行日誌'),
    el('p', task.log_note, 'muted'),
    el('pre', task.log === null ? '日誌不存在或不在允許的資料範圍。' : task.log || '日誌為空。'),
  );
  const raw = el('details');
  raw.append(
    el('summary', '原始結果與來源'),
    el('p', `${task.root} / ${task.source}`, 'scope'),
    el(
      'p',
      `紀錄檔更新：${date(task.recorded_at)} · 已合併 ${task.copies} 份副本（非任務執行次數）`,
      'muted',
    ),
    el('pre', JSON.stringify(task.raw, null, 2)),
  );
  panel.append(raw);
}
