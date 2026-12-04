/** 時間、位元組與版本字串；只格式化，不碰 DOM。 */

/**
 * @param {string|Date|null|undefined} value
 * @returns {string}
 */
export const date = (value) =>
  value ? new Date(value).toLocaleString('zh-TW', { hour12: false }) : '尚無讀值';

/**
 * @param {string|Date|null|undefined} value
 * @returns {string}
 */
export const clock = (value) =>
  value ? new Date(value).toLocaleTimeString('zh-TW', { hour12: false }) : '尚無讀值';

/**
 * @param {number|undefined|null} value
 * @returns {string}
 */
export const bytes = (value) =>
  typeof value === 'number' ? `${(value / 1024 ** 3).toFixed(2)} GiB` : '未知';

/** @returns {string} 本地時區偏移說明。 */
export function timezoneLabel() {
  const offset = -new Date().getTimezoneOffset();
  const sign = offset >= 0 ? '+' : '-';
  const hours = String(Math.floor(Math.abs(offset) / 60)).padStart(2, '0');
  const minutes = String(Math.abs(offset) % 60).padStart(2, '0');
  return `畫面時間：本地 UTC${sign}${hours}:${minutes}`;
}

/**
 * @param {import('./types.js').WorkerVersion|null|undefined} version
 * @returns {string}
 */
export const shortVersion = (version) =>
  version?.commit ? `${version.commit.slice(0, 7)}${version.dirty ? ' · dirty' : ''}` : '未知';

/**
 * @param {import('./types.js').WorkerVersion|null|undefined} a
 * @param {import('./types.js').WorkerVersion|null|undefined} b
 * @returns {boolean}
 */
export const sameVersion = (a, b) => !!a && !!b && a.commit === b.commit && !!a.dirty === !!b.dirty;

/**
 * @param {import('./types.js').WorkerVersion|null|undefined} a
 * @param {import('./types.js').WorkerVersion|null|undefined} b
 * @returns {boolean}
 */
export const sameWorkerVersion = (a, b) =>
  !!a &&
  !!b &&
  (a.content_sha256 && b.content_sha256
    ? a.content_sha256 === b.content_sha256
    : a.commit === b.commit && !!a.dirty === !!b.dirty);

/**
 * @param {import('./types.js').WorkerVersion|null|undefined} version
 * @returns {string}
 */
export const versionNote = (version) =>
  version?.commit
    ? `${shortVersion(version)}（${version.source || 'unknown'}）${version.release_id ? ` · release ${version.release_id}` : ''}${version.protocol_version ? ` · 協定 ${version.protocol_version}` : ''}`
    : '未知（後端未回報）';

/**
 * @param {string|null|undefined} value
 * @param {string} [zero]
 * @returns {string}
 */
export function relative(value, zero = '即將') {
  if (!value) return '—';
  const seconds = Math.round((new Date(value) - Date.now()) / 1000);
  return seconds > 0 ? `${seconds} 秒後` : zero;
}
