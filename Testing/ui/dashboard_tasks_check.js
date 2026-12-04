#!/usr/bin/env node
/**
 * 以 headless Chrome 檢查任務與成果頁在指定視窗的排版。
 *
 * 驗證沒有水平溢出、任務列與詳情存在，並保留截圖；用於手機與 iPad 寬度。
 * 證據預設寫到 data/runs/<UTC>-dashboard-tasks/。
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
  const url = option('url', 'http://127.0.0.1:18645');
  const width = Number(option('width', '390'));
  const height = Number(option('height', '844'));
  const output = path.resolve(option('output', path.join(ROOT, 'data', 'runs', `${STAMP}-dashboard-tasks`)));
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
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.click('button[data-view="tasks"]');
    await page.waitForTimeout(1200);
    const layout = await page.evaluate(() => ({
      horizontalOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
      rows: document.querySelectorAll('#task-list .task').length,
      hasDetail: !!document.querySelector('#detail .detail-head'),
      selected: !!document.querySelector('#task-list .task.selected'),
      bottomPadding: parseFloat(getComputedStyle(document.querySelector('main')).paddingBottom),
      statsColumns: getComputedStyle(document.querySelector('#stats')).gridTemplateColumns.split(' ').length,
    }));
    record('任務列表有資料', layout.rows > 0, `${layout.rows} 筆`);
    record('預設顯示任務詳情', layout.hasDetail, layout.hasDetail ? '已載入' : '缺少詳情');
    record('選取狀態可見', layout.selected, layout.selected ? '已選取' : '未選取');
    if (width <= 900) record('窄螢幕統計改兩欄', layout.statsColumns === 2, `${layout.statsColumns} 欄`);
    record('頁面沒有水平溢出', !layout.horizontalOverflow, `${width}×${height}`);
    record('底部保留安全間距', layout.bottomPadding >= 24, `${layout.bottomPadding}px`);
    record('沒有 JavaScript 錯誤', errors.length === 0, errors.join(' | ') || '無');
    await page.screenshot({ path: path.join(output, 'screenshot.png'), fullPage: true });
    fs.writeFileSync(
      path.join(output, 'observations.json'),
      JSON.stringify(
        {
          url,
          width,
          height,
          checkedAt: new Date().toISOString(),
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
