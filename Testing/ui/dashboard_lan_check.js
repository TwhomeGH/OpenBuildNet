#!/usr/bin/env node
/**
 * 以 headless Chrome 檢查 LAN token 面板與首次連線行為。
 *
 * 主機頁面（loopback）應顯示含 token 的 LAN 網址、複製與重新產生按鈕；
 * 平板頁面（LAN）用同一網址通過 cookie 後，不應再看到網址或輪替按鈕。
 * 重新產生的 POST 以 route 攔截回覆，不會改動實際 token。
 * 證據寫到 data/runs/<UTC>-dashboard-lan/，保留在本專案內。
 */
const { chromium } = require('playwright-core');
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..', '..');
const STAMP = new Date().toISOString().replace(/[-:]|\.\d+/g, '');

/** 讀取 --name value 形式的路徑參數。 */
function option(name, fallback) {
  const index = process.argv.indexOf(`--${name}`);
  return index > -1 ? process.argv[index + 1] : fallback;
}

/** 產生本次驗收批次的 Markdown 摘要。 */
function summary({ url, output, checks, observations }) {
  const rows = checks.map(({ name, ok, skipped, detail }) =>
    `| ${name} | ${skipped ? '略過' : ok ? '通過' : '失敗'} | ${detail || ''} |`);
  return [
    `# LAN token 面板驗收（${STAMP}）`,
    '',
    `- 主機頁面：${url}`,
    `- 裝置頁面：${observations.lanUrl || '未取得'}`,
    `- 檢查時間：${observations.checkedAt}`,
    `- 結論：${checks.filter(check => check.ok && !check.skipped).length}/${checks.filter(check => !check.skipped).length} 通過`,
    '',
    '| 檢查 | 結果 | 說明 |',
    '| --- | --- | --- |',
    ...rows,
    '',
    '重新產生的 POST 由瀏覽器攔截回覆，不會改動實際 token；截圖與紀錄中的 token 已遮蔽。',
    `證據：${path.relative(output, path.join(output, 'host.png'))}、${path.relative(output, path.join(output, 'client.png'))}、observations.json`,
    '',
    '重新執行：`node Testing/ui/dashboard_lan_check.js --url ' + url + '`',
    '',
  ].join('\n');
}

(async () => {
  const url = option('url', 'http://127.0.0.1:18630');
  const output = path.resolve(option('output', path.join(ROOT, 'data', 'runs', `${STAMP}-dashboard-lan`)));
  fs.mkdirSync(output, { recursive: true });

  const checks = [];
  /** 記錄一項檢查結果；skipped 代表環境不具備該情境。 */
  const record = (name, ok, detail, skipped = false) => checks.push({ name, ok, detail, skipped });

  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const host = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
    await host.goto(url, { waitUntil: 'networkidle' });
    await host.click('button[data-view="nodes"]');
    await host.waitForTimeout(1500);

    const lanUrl = await host.inputValue('.lan-url');
    const redacted = lanUrl.replace(/\?token=.*/, '?token=…');
    record('主機頁面顯示 LAN 網址', /^http:\/\/.+\/\?token=.+/.test(lanUrl), '含 token 的完整網址');
    record('網址提供複製按鈕', await host.locator('.lan-access button', { hasText: '複製網址' }).count() === 1,
      '複製網址');
    record('網址提供重新產生按鈕', await host.locator('.lan-access button', { hasText: '重新產生 token' }).count() === 1,
      '重新產生 token');

    await host.route('**/api/token/rotate', route => route.fulfill({
      status: 200,
      contentType: 'application/json; charset=utf-8',
      body: JSON.stringify({ url: 'http://192.168.0.102:18630/?token=ui-rotated' }),
    }));
    host.on('dialog', dialog => dialog.accept());
    await host.click('.lan-access button:has-text("重新產生 token")');
    await host.waitForFunction(() => document.querySelector('.lan-url')?.value.includes('ui-rotated'));
    const rotated = await host.inputValue('.lan-url');
    const notice = await host.locator('.lan-access .callout').textContent();
    record('重新產生後更新網址', rotated.includes('ui-rotated'), '已更新畫面上的網址');
    record('重新產生後提示其他裝置需重連', /其他裝置/.test(notice), notice);
    // 截圖前遮蔽 token；實際值已在上面以程式檢查。
    await host.evaluate(() => {
      const input = document.querySelector('.lan-url');
      if (input) input.value = input.value.replace(/\?token=.*/, '?token=…');
    });
    await host.screenshot({ path: path.join(output, 'host.png'), fullPage: true });

    const client = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
    await client.goto(lanUrl, { waitUntil: 'networkidle' });
    await client.click('button[data-view="nodes"]');
    await client.waitForTimeout(1500);
    const clientCards = await client.$$eval('#nodes .node', nodes => nodes.map(node => node.innerText));
    record('LAN 頁面以網址換 cookie 後載入', clientCards.length > 0, `${clientCards.length} 張卡片`);
    record('LAN 頁面不顯示含 token 的網址', await client.locator('.lan-access').count() === 0,
      '未出現 LAN 存取面板');
    record('LAN 頁面仍標示 LAN 連線', /（LAN · 需 token）/.test(clientCards[0] || ''), '本機卡片標示');
    await client.screenshot({ path: path.join(output, 'client.png'), fullPage: true });

    const observations = {
      url, lanUrl: redacted, rotated, notice, checkedAt: new Date().toISOString(), clientCards, checks,
    };
    fs.writeFileSync(path.join(output, 'observations.json'), JSON.stringify(observations, null, 2));
    fs.writeFileSync(path.join(output, 'README.md'), summary({ url, output, checks, observations }));
    console.log(`證據目錄：${output}`);
    console.log(checks.map(({ name, ok, detail }) => `${ok ? 'OK  ' : 'FAIL'} ${name}：${detail}`).join('\n'));
    process.exitCode = checks.every(check => check.ok || check.skipped) ? 0 : 1;
  } catch (error) {
    console.error(`檢查失敗：${error.message}`);
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();
