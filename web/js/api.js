/** 讀取 JSON API；保留 HTTP 狀態供畫面提示。 */
export async function get(url) {
  const response = await fetch(url);
  if (!response.ok) throw Error(`讀取失敗（HTTP ${response.status}）`);
  return response.json();
}
