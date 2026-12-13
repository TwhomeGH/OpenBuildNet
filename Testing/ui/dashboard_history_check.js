#!/usr/bin/env node
/**
 * 以 headless Chrome 檢查「派工歷史」頁。
 *
 * 使用 Playwright route 提供固定的 /api/status、/api/tasks 與 history 回覆，
 * 只驗證前端渲染與響應式版面；後端 history 契約由 Python 測試涵蓋。
 * 證據預設寫到 data/runs/<UTC>-dashboard-history/。
 */
const { chromium } = require('playwright-core');
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..', '..');
const STAMP = new Date().toISOString().replace(/[-:]|\.\d+/g, '');

/** 讀取 --name value 參數。 */
function option(name, fallback) {
  const index = process.argv.indexOf(`--${name}`);
  return index > -1 ? process.argv[index + 1] : fallback;
}

/** 固定的 history fixture；不連線 worker。 */
const history = {
  schema: 'openbuildnet.worker-history.v1',
  generated_at: '2026-12-13T00:00:00+00:00',
  total: 3,
  succeeded: 2,
  failed: 1,
  timed_out: 0,
  legacy: 1,
  last_24h: 2,
  last_7d: 3,
  duration_p50_seconds: 12.5,
  duration_p95_seconds: 30.2,
  input_bytes: 1234,
  artifact_bytes: 5678,
  log_bytes: 9012,
  oldest_retained_at: '2026-12-12T00:00:00+00:00',
  last_task_at: '2026-12-13T00:00:00+00:00',
  truncated: false,
  active_task: null,
  items: [
    {
      task_id: 'a'.repeat(32),
      status: 'succeeded',
      started_at: '2026-12-13T00:00:00+00:00',
      ended_at: '2026-12-13T00:00:12+00:00',
      duration_seconds: 12.5,
      input_bytes: 1234,
      artifact_bytes: 5678,
      log_bytes: 9012,
      error: null,
      cleanup_error: null,
      recorded_at: '2026-12-13T00:00:12+00:00',
      legacy: false,
    },
    {
      task_id: 'b'.repeat(32),
      status: 'failed',
      started_at: null,
      ended_at: null,
      duration_seconds: null,
      input_bytes: null,
      artifact_bytes: null,
      log_bytes: null,
      error: 'exit 7',
      cleanup_error: null,
      recorded_at: '2026-12-12T00:00:00+00:00',
      legacy: true,
    },
  ],
};

/** 固定本機 macOS 建構任務；讓歷史頁同時驗證 local 與 worker 兩段。 */
const localTask = {
  id: 'c'.repeat(32),
  kind: 'ios.ipa',
  case: 'BuildServiceProbe v6',
  node: 'build-macos',
  status: 'succeeded',
  duration: 345.88,
  input_bytes: 123,
  artifact_bytes: 456,
  log_bytes: 789,
  recorded_at: '2026-12-13T12:32:27+00:00',
};

/** 固定 status；讓頁面不需要 SSH 或本機 Docker。 */
const status = {
  sample_seconds: 15,
  local: null,
  local_version: { commit: 'a'.repeat(40), dirty: false, source: 'git', protocol_version: 1 },
  server: {
    pid: 1,
    started_at: '2026-12-13T00:00:00+00:00',
    port: 18645,
    host: '127.0.0.1',
    lan: false,
    protocol_version: 1,
    features: ['history'],
    version_at_start: { commit: 'a'.repeat(40), dirty: false, source: 'git' },
    version_on_disk: { commit: 'a'.repeat(40), dirty: false, source: 'git' },
  },
  peers: {
    'build-arch': {
      state: 'online',
      checking: false,
      checked_at: '2026-12-13T00:00:00+00:00',
      next_check_at: '2099-12-13T00:00:15+00:00',
      last_success: '2026-12-13T00:00:00+00:00',
      failures: 0,
      error: null,
      maintenance_until: null,
      data: {
        available: 1,
        admission: { accepting: true, reason: null },
        active_task: null,
        worker_version: { commit: 'a'.repeat(40), dirty: false, source: 'bundle' },
        resources: { memory: { available_bytes: 1024 ** 3 } },
        resource_pools: {},
      },
    },
  },
};

/** 產生本次驗收摘要。 */
function summary({ url, output, checks, observations }) {
  const rows = checks.map(
    ({ name, ok, skipped, detail }) =>
      `| ${name} | ${skipped ? '略過' : ok ? '通過' : '失敗'} | ${detail || ''} |`,
  );
  return [
    `# 派工歷史頁驗收（${STAMP}）`,
    '',
    `- 頁面：${url}`,
    `- 視窗：${observations.width}×${observations.height}`,
    '- 資料：Playwright route 固定 fixture；不代表真實 worker 內容',
    `- 結論：${checks.filter((check) => check.ok && !check.skipped).length}/${checks.filter((check) => !check.skipped).length} 通過`,
    '',
    '| 檢查 | 結果 | 說明 |',
    '| --- | --- | --- |',
    ...rows,
    '',
    '證據：screenshot.png、observations.json',
    '',
    '重新執行：`node Testing/ui/dashboard_history_check.js --url ' + url + '`',
    '',
  ].join('\n');
}

(async () => {
  const url = option('url', 'http://127.0.0.1:18645');
  const output = path.resolve(
    option('output', path.join(ROOT, 'data', 'runs', `${STAMP}-dashboard-history`)),
  );
  const width = Number(option('width', '1200'));
  const height = Number(option('height', '900'));
  const wait = Number(option('wait', '800'));
  fs.mkdirSync(output, { recursive: true });
  const checks = [];
  const record = (name, ok, detail, skipped = false) => checks.push({ name, ok, detail, skipped });

  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width, height } });
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    page.on('console', (message) => {
      if (message.type() === 'error') errors.push(message.text());
    });
    await page.route('**/api/status', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(status) }),
    );
    await page.route('**/api/tasks', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ tasks: [localTask], invalid_records: 0, roots: ['data/runs'] }),
      }),
    );
    await page.route('**/api/peers/build-arch/history*', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(history),
      }),
    );
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.click('button[data-view="history"]');
    await page.waitForTimeout(wait);

    const heading = await page.textContent('#heading');
    const panels = await page.$$eval('#history-list .history-panel', (nodes) => nodes.length);
    const localPanels = await page.$$eval('#history-list .history-local', (nodes) => nodes.length);
    const text = await page.textContent('#history-list');
    const items = await page.$$eval('#history-list .history-item', (nodes) => nodes.length);
    const coverage = await page.$$eval('#history-list .panel-heading .muted', (nodes) =>
      nodes.map((node) => node.textContent),
    );
    const coverageText = coverage.join(' · ');
    const layout = await page.evaluate(() => ({
      horizontalOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
      railPosition: getComputedStyle(document.querySelector('.rail')).position,
    }));
    record('頁首切換到派工歷史', heading.includes('派工歷史'), heading);
    record('本機 macOS 歷史面板存在', localPanels === 1 && /本機 macOS 建構歷史/.test(text), `${localPanels} 個`);
    record('每個 worker 有一個歷史面板', panels === 2, `${panels} 個`);
    record('顯示累計任務與用量', /任務總數/.test(text) && /p50 耗時/.test(text), text.slice(0, 120));
    record('顯示 legacy 覆蓋範圍', /legacy/.test(coverageText), coverageText);
    record('列出本機與 worker 最近任務', items === 3, `${items} 筆`);
    record('頁面沒有水平溢出', !layout.horizontalOverflow, `${width}×${height}`);
    if (width <= 1100) record('窄螢幕導覽改為頂部', layout.railPosition === 'static', layout.railPosition);
    record('沒有 JavaScript 錯誤', errors.length === 0, errors.join(' | '));

    const oldPage = await browser.newPage({ viewport: { width, height } });
    const oldErrors = [];
    oldPage.on('pageerror', (error) => oldErrors.push(error.message));
    oldPage.on('console', (message) => {
      if (message.type() === 'error') oldErrors.push(message.text());
    });
    await oldPage.route('**/api/status', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ ...status, server: { ...status.server, features: [] } }),
      }),
    );
    await oldPage.route('**/api/tasks', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ tasks: [localTask], invalid_records: 0, roots: ['data/runs'] }),
      }),
    );
    await oldPage.goto(url, { waitUntil: 'networkidle' });
    await oldPage.click('button[data-view="history"]');
    await oldPage.waitForTimeout(wait);
    const oldText = await oldPage.textContent('#history-list');
    record(
      '舊版 dashboard 顯示重啟提示而非 HTTP 404',
      /舊版程式/.test(oldText) && /本機 macOS 建構歷史/.test(oldText) && !/HTTP 404/.test(oldText),
      oldText.slice(0, 160),
    );
    record('舊版頁面沒有 JavaScript 錯誤', oldErrors.length === 0, oldErrors.join(' | '));
    await oldPage.close();

    const observations = {
      width,
      height,
      checkedAt: new Date().toISOString(),
      heading,
      panels,
      items,
      coverage,
      coverageText,
      errors,
      text: text.replace(/\s+/g, ' ').slice(0, 500),
    };
    await page.screenshot({ path: path.join(output, 'screenshot.png'), fullPage: true });
    fs.writeFileSync(path.join(output, 'observations.json'), JSON.stringify(observations, null, 2));
    fs.writeFileSync(
      path.join(output, 'README.md'),
      summary({ url, output, checks, observations }),
    );
    const failed = checks.filter((check) => !check.ok && !check.skipped);
    console.log(JSON.stringify({ output, checks, failed: failed.length }, null, 2));
    process.exitCode = failed.length ? 1 : 0;
  } finally {
    await browser.close();
  }
})();
