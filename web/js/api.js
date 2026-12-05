/** 讀取 JSON API；保留 HTTP 狀態供畫面提示。
 *
 * @param {string} url API 路徑。
 * @returns {Promise<any>} 解析後的回應。
 */
export async function get(url) {
  const response = await fetch(url);
  if (response.status === 401) {
    window.location.assign('/login');
    throw Error('需要重新解鎖');
  }
  if (!response.ok) throw Error(`讀取失敗（HTTP ${response.status}）`);
  return response.json();
}
