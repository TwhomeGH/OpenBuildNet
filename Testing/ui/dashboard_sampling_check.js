#!/usr/bin/env node
/**
 * 以 headless Chrome 檢查設備監控頁的取樣狀態。
 *
 * 驗證頁首的畫面讀取時間、頁尾揭露的取樣週期、每個 worker 的取樣狀態、
 * 倒數是否隨時間遞減，以及展開的診斷面板能否撐過 3 秒重繪。
 * 證據預設寫到 data/runs/<UTC>-dashboard-ui/，保留在本專案內供事後追查，
 * 不散落到系統暫存目錄；data/runs 由 Git 忽略。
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
    `# 設備監控取樣狀態驗收（${STAMP}）`,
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
    `證據：${path.relative(output, path.join(output, 'screenshot.png'))}、observations.json`,
    '',
    '重新執行：`node Testing/ui/dashboard_sampling_check.js --url ' + url + '`',
    '',
  ].join('\n');
}

(async () => {
  const url = option('url', 'http://127.0.0.1:18621');
  const width = Number(option('width', '1600'));
  const height = Number(option('height', '1000'));
  const output = path.resolve(option('output', path.join(ROOT, 'data', 'runs', `${STAMP}-dashboard-ui`)));
  fs.mkdirSync(output, { recursive: true });

  const checks = [];
  /** 記錄一項檢查結果；skipped 代表環境不具備該情境。 */
  const record = (name, ok, detail, skipped = false) => checks.push({ name, ok, detail, skipped });

  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width, height } });
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.click('button[data-view="nodes"]');
    await page.waitForTimeout(1200);

    const updated = await page.textContent('#updated');
    const cadence = await page.textContent('#cadence');
    const timezone = await page.textContent('#timezone');
    const cards = await page.$$eval('#nodes .node', (nodes) => nodes.map((node) => node.innerText));
    const peers = cards.slice(1);
    record('頁首顯示畫面讀取時間', /畫面讀取 \d{2}:\d{2}:\d{2}/.test(updated), updated);
    record('頁尾揭露取樣週期', /worker 每 \d+ 秒取樣/.test(cadence), cadence);
    record('頁尾標示本地時區', /本地 UTC[+-]\d{2}:\d{2}/.test(timezone), timezone);
    record(
      '每個 worker 都有取樣狀態',
      peers.length > 0 && peers.every((text) => /下次取樣|取樣失敗|取樣中|等待首次取樣/.test(text)),
      `${peers.length} 張卡片`,
    );
    record(
      'worker 卡片顯示版本',
      peers.length > 0 && peers.every((text) => /worker 版本/.test(text)),
      `${peers.length} 張卡片`,
    );
    record('本機卡片顯示版本', /本機版本/.test(cards[0] || ''), '本機版本列');
    record('本機卡片顯示 dashboard 協定', /協定 \d+/.test(cards[0] || ''), '協定');
    record(
      'worker 卡片顯示協定',
      peers.length > 0 && peers.every((text) => /協定 \d+/.test(text)),
      `${peers.length} 張卡片`,
    );
    record('本機卡片顯示 process 資訊', /PID \d+ · 啟動/.test(cards[0] || ''), 'PID 與啟動時間');
    record(
      'worker 卡片顯示診斷來源',
      peers.length > 0 && peers.every((text) => /診斷：(主機原生|容器內)/.test(text)),
      '診斷來源',
    );
    record(
      'worker 卡片顯示監看服務',
      peers.length > 0 && peers.every((text) => /監看服務：/.test(text)),
      '服務狀態',
    );

    const countdown = page.locator('#nodes .node [data-countdown]').first();
    let before = null;
    let after = null;
    let detailsPersisted = null;
    if (await countdown.count()) {
      before = await countdown.textContent();
      const details = page.locator('#nodes .node:has(details) details').first();
      if (await details.count()) {
        await details.evaluate((node) => {
          node.open = true;
        });
        await page.waitForTimeout(3400);
        detailsPersisted = await page
          .locator('#nodes .node:has(details) details')
          .first()
          .evaluate((node) => node.open);
        record('展開的診斷面板通過重繪', detailsPersisted, detailsPersisted ? '仍保持展開' : '重繪後被收合');
      } else {
        record('展開的診斷面板通過重繪', true, '沒有可展開的診斷面板', true);
      }
      after = await countdown.textContent();
      record('倒數隨時間遞減', before !== after || /即將/.test(before || ''), `${before} → ${after}`);
    } else {
      record('倒數隨時間遞減', true, '沒有可用的取樣排程', true);
    }

    const layout = await page.evaluate(() => ({
      horizontalOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
      bottomPadding: parseFloat(getComputedStyle(document.querySelector('main')).paddingBottom),
      nodeColumns: getComputedStyle(document.querySelector('#nodes')).gridTemplateColumns.split(' ').length,
    }));
    record('頁面沒有水平溢出', !layout.horizontalOverflow, `${width}×${height}`);
    record('底部保留安全間距', layout.bottomPadding >= 24, `${layout.bottomPadding}px`);
    if (width <= 900) record('窄螢幕設備卡改單欄', layout.nodeColumns === 1, `${layout.nodeColumns} 欄`);
    await page.screenshot({ path: path.join(output, 'screenshot.png'), fullPage: true });
    const observations = {
      url,
      width,
      height,
      checkedAt: new Date().toISOString(),
      updated,
      cadence,
      timezone,
      cards,
      layout,
      countdown: { before, after },
      detailsPersisted,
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
