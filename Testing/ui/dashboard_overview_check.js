#!/usr/bin/env node
/**
 * 以 headless Chrome 檢查全局總覽頁。
 *
 * 驗證頁首、摘要、節點表格、七個欄位與 JavaScript 錯誤；可指定 --expect 檢查
 * 特定節點狀態，例如離線節點應顯示「取樣失敗」。證據預設寫到
 * data/runs/<UTC>-dashboard-overview/，保留在本專案內。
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
  const rows = checks.map(
    ({ name, ok, skipped, detail }) =>
      `| ${name} | ${skipped ? '略過' : ok ? '通過' : '失敗'} | ${detail || ''} |`,
  );
  return [
    `# 全局總覽驗收（${STAMP}）`,
    '',
    `- 頁面：${url}`,
    `- 視窗：${observations.width}×${observations.height}`,
    `- 檢查時間：${observations.checkedAt}`,
    `- 結論：${checks.filter((check) => check.ok && !check.skipped).length}/${checks.filter((check) => !check.skipped).length} 通過`,
    '',
    '| 檢查 | 結果 | 說明 |',
    '| --- | --- | --- |',
    ...rows,
    '',
    '證據：screenshot.png、observations.json',
    '',
    '重新執行：`node Testing/ui/dashboard_overview_check.js --url ' + url + '`',
    '',
  ].join('\n');
}

(async () => {
  const url = option('url', 'http://127.0.0.1:18643');
  const output = path.resolve(
    option('output', path.join(ROOT, 'data', 'runs', `${STAMP}-dashboard-overview`)),
  );
  const expect = option('expect', '');
  const wait = Number(option('wait', '1500'));
  const width = Number(option('width', '1600'));
  const height = Number(option('height', '1000'));
  fs.mkdirSync(output, { recursive: true });

  const checks = [];
  /** 記錄一項檢查結果；skipped 代表環境不具備該情境。 */
  const record = (name, ok, detail, skipped = false) => checks.push({ name, ok, detail, skipped });

  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width, height } });
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    page.on('console', (message) => {
      if (message.type() === 'error') errors.push(message.text());
    });
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.click('button[data-view="overview"]');
    await page.waitForTimeout(wait);

    const heading = await page.textContent('#heading');
    const summaryText = await page.textContent('#overview-summary');
    const headers = await page.$$eval('.overview-table th', (nodes) =>
      nodes.map((node) => node.textContent.trim()),
    );
    const rows = await page.$$eval('#overview-rows tr', (nodes) => nodes.map((node) => node.innerText));
    const cells = await page.$$eval('#overview-rows tr:first-child td', (nodes) => nodes.length);
    const recentRows = await page.$$eval('#overview-recent .recent-result', (nodes) =>
      nodes.map((node) => node.innerText),
    );
    const recentCount = await page.textContent('#overview-recent-count');
    const layout = await page.evaluate(() => ({
      railPosition: getComputedStyle(document.querySelector('.rail')).position,
      tableDisplay: getComputedStyle(document.querySelector('.overview-table')).display,
      horizontalOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
      bottomPadding: parseFloat(getComputedStyle(document.querySelector('main')).paddingBottom),
    }));
    record('頁首切換到全局總覽', heading.includes('全局總覽'), heading);
    record(
      '摘要含已設定節點與本機任務',
      /已設定節點/.test(summaryText) && /本機任務/.test(summaryText),
      summaryText.replace(/\s+/g, ' '),
    );
    record(
      '表格欄位完整',
      headers.length === 6 &&
        ['節點', '狀態', '最後回報', '名額／接單', '執行中任務', '版本'].every((label) =>
          headers.includes(label),
        ),
      headers.join(' / '),
    );
    record('節點列存在', rows.length > 0, `${rows.length} 列`);
    record('節點列有六個欄位', cells === 6, `${cells} 欄`);
    record(
      '最近結果列出本機任務',
      recentRows.length > 0 && /共 \d+ 筆/.test(recentCount),
      `${recentRows.length} 筆 · ${recentCount}`,
    );
    record('頁面沒有水平溢出', !layout.horizontalOverflow, `${width}×${height}`);
    record('底部保留安全間距', layout.bottomPadding >= 24, `${layout.bottomPadding}px`);
    if (width <= 1100) record('窄螢幕導覽改為頂部', layout.railPosition === 'static', layout.railPosition);
    if (width <= 820) record('窄螢幕節點表改為卡片', layout.tableDisplay === 'block', layout.tableDisplay);
    if (expect)
      record(
        `狀態包含「${expect}」`,
        rows.some((row) => row.includes(expect)),
        rows.join(' | '),
      );
    record('沒有 JavaScript 錯誤', errors.length === 0, errors.join(' | ') || '無');

    await page.screenshot({ path: path.join(output, 'screenshot.png'), fullPage: true });
    const observations = {
      url,
      checkedAt: new Date().toISOString(),
      expect,
      wait,
      width,
      height,
      heading,
      summaryText,
      headers,
      rows,
      cells,
      recentRows,
      recentCount,
      layout,
      errors,
      checks,
    };
    fs.writeFileSync(path.join(output, 'observations.json'), JSON.stringify(observations, null, 2));
    fs.writeFileSync(path.join(output, 'README.md'), summary({ url, output, checks, observations }));
    console.log(`證據目錄：${output}`);
    console.log(
      checks.map(({ name, ok, detail }) => `${ok ? 'OK  ' : 'FAIL'} ${name}：${detail}`).join('\n'),
    );
    process.exitCode = checks.every((check) => check.ok || check.skipped) ? 0 : 1;
  } catch (error) {
    console.error(`檢查失敗：${error.message}`);
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();
