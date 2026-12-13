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
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw Error(data?.error || `讀取失敗（HTTP ${response.status}）`);
  }
  return response.json();
}

/**
 * 送出 JSON 寫入請求；LAN 授權失效時導向解鎖頁。
 *
 * @param {string} url API 路徑。
 * @param {unknown} body 要序列化的內容。
 * @returns {Promise<any>} 解析後的回應。
 */
export async function postJson(url, body) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (response.status === 401) {
    window.location.assign('/login');
    throw Error('需要重新解鎖');
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw Error(data?.error || `寫入失敗（HTTP ${response.status}）`);
  return data;
}
