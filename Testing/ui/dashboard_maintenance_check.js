#!/usr/bin/env node
/**
 * 以 headless Chrome 驗證設備卡片的維護切換。
 *
 * 需要一個已知不可達 worker 的 dashboard，例如以 --peer nobody@192.0.2.1
 * 啟動。腳本會暫停取樣、確認卡片進入維護，再恢復並確認回到失敗／重試狀態。
 * 證據預設寫到 data/runs/<UTC>-dashboard-maintenance/。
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

(async () => {
  const url = option('url', 'http://127.0.0.1:18650');
  const peer = option('peer', 'nobody@192.0.2.1');
  const width = Number(option('width', '1024'));
  const height = Number(option('height', '768'));
  const output = path.resolve(
    option('output', path.join(ROOT, 'data', 'runs', `${STAMP}-dashboard-maintenance`)),
  );
  fs.mkdirSync(output, { recursive: true });
  const checks = [];
  /** 記錄一項檢查結果。 */
  const record = (name, ok, detail) => checks.push({ name, ok, detail });

  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width, height } });
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    page.on('console', (message) => {
      if (message.type() === 'error') errors.push(message.text());
    });
    page.on('dialog', (dialog) => dialog.accept());
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.click('button[data-view="nodes"]');
    await page.waitForTimeout(800);

    const card = page.locator('#nodes .node').filter({ hasText: peer }).first();
    const initialText = await card.innerText();
    record(
      '卡片顯示設為維護按鈕',
      (await card.locator('button', { hasText: '設為維護' }).count()) === 1,
      initialText.split('\n')[0],
    );
    await card.locator('button', { hasText: '設為維護' }).click();
    await page.waitForFunction(
      (target) =>
        [...document.querySelectorAll('#nodes .node')].some(
          (node) => node.innerText.includes(target) && node.innerText.includes('維護中（暫停取樣）'),
        ),
      peer,
      { timeout: 10000 },
    );
    const maintenanceText = await card.innerText();
    record('切換後顯示維護中', maintenanceText.includes('維護中（暫停取樣）'), '暫停取樣');
    record(
      '切換後提供恢復取樣',
      (await card.locator('button', { hasText: '恢復取樣' }).count()) === 1,
      '恢復取樣',
    );
    await page.screenshot({ path: path.join(output, 'maintenance.png'), fullPage: true });

    await card.locator('button', { hasText: '恢復取樣' }).click();
    await page.waitForFunction(
      (target) =>
        [...document.querySelectorAll('#nodes .node')].some(
          (node) => node.innerText.includes(target) && node.innerText.includes('設為維護'),
        ),
      peer,
      { timeout: 10000 },
    );
    const resumedText = await card.innerText();
    record('恢復後不再顯示維護中', !resumedText.includes('維護中（暫停取樣）'), '已恢復');
    record(
      '恢復後重新提供設為維護',
      (await card.locator('button', { hasText: '設為維護' }).count()) === 1,
      '設為維護',
    );
    record(
      '恢復後回到失敗／重試狀態',
      /取樣失敗|等待首次取樣|取樣中/.test(resumedText),
      resumedText.split('\n').slice(0, 4).join(' '),
    );
    await page.screenshot({ path: path.join(output, 'resumed.png'), fullPage: true });

    const layout = await page.evaluate(() => ({
      horizontalOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
      bottomPadding: parseFloat(getComputedStyle(document.querySelector('main')).paddingBottom),
    }));
    record('頁面沒有水平溢出', !layout.horizontalOverflow, `${width}×${height}`);
    record('底部保留安全間距', layout.bottomPadding >= 24, `${layout.bottomPadding}px`);
    record('沒有 JavaScript 錯誤', errors.length === 0, errors.join(' | ') || '無');

    fs.writeFileSync(
      path.join(output, 'observations.json'),
      JSON.stringify(
        {
          url,
          peer,
          width,
          height,
          checkedAt: new Date().toISOString(),
          initialText,
          maintenanceText,
          resumedText,
          layout,
          errors,
          checks,
        },
        null,
        2,
      ),
    );
    console.log(`證據目錄：${output}`);
    console.log(
      checks.map(({ name, ok, detail }) => `${ok ? 'OK  ' : 'FAIL'} ${name}：${detail}`).join('\n'),
    );
    process.exitCode = checks.every((check) => check.ok) ? 0 : 1;
  } catch (error) {
    console.error(`檢查失敗：${error.message}`);
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();
