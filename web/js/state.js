/** 共享的瀏覽器端狀態與顯示常數。 */

/** @type {import('./types.js').AppState} */
export const state = { tasks: [], selected: null, detail: null, busy: false, lanNotice: '', snapshot: null };

/** @type {Record<string, [string, string]>} */
export const statuses = {
  succeeded: ['✓ 執行成功', 'good'],
  failed: ['× 執行失敗', 'bad'],
  timed_out: ['◷ 執行逾時', 'wait'],
  running: ['◌ 執行中', 'wait'],
};

/** 設備狀態只讀記憶體快照，比任務索引更頻繁同步。 @type {number} */
export const STATUS_MS = 3000;
