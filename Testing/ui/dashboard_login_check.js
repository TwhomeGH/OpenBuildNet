#!/usr/bin/env node
/**
 * 以 headless Chrome 驗證 LAN token 遺失後可由 /login 重新解鎖。
 *
 * 登入頁、cookie 屬性、重新開啟瀏覽器後的持久性；不把 token 寫進證據。
 * 需要一個以 --host 非 loopback 啟動的 dashboard，並提供 token 檔案。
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
  const url = option('url', 'http://127.0.0.1:18647');
  const loopbackUrl = option('loopback-url', (() => {
    const port = new URL(url).port;
    return `http://127.0.0.1:${port}/`;
  })());
  const width = Number(option('width', '1024'));
  const height = Number(option('height', '768'));
  const tokenFile = path.resolve(option('token-file', path.join(ROOT, 'data', 'dashboard-token')));
  const output = path.resolve(option('output', path.join(ROOT, 'data', 'runs', `${STAMP}-dashboard-login`)));
  const token = fs.readFileSync(tokenFile, 'utf8').trim();
  fs.mkdirSync(output, { recursive: true });
  const checks = [];
  /** 記錄一項檢查結果。 */
  const record = (name, ok, detail) => checks.push({ name, ok, detail });

  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const context = await browser.newContext({ viewport: { width, height } });
    const page = await context.newPage();
    await page.goto(url, { waitUntil: 'networkidle' });
    const loginText = await page.textContent('body');
    record('未登入時顯示解鎖頁', /需要解鎖/.test(loginText) && /token/.test(loginText), '需要解鎖');
    record(
      '解鎖頁有 token 表單',
      (await page.locator('form[action="/login"] input[name="token"]').count()) === 1,
      '1 個表單',
    );
    await page.screenshot({ path: path.join(output, 'login.png'), fullPage: true });

    await page.fill('#token', token);
    await page.click('form[action="/login"] button[type="submit"]');
    await page.waitForSelector('#heading', { timeout: 10000 });
    record('token 登入後回到首頁', (await page.textContent('#heading')).includes('任務與成果'), url);

    const cookies = await context.cookies(url);
    const cookie = cookies.find((item) => item.name === 'obn_token');
    const persistent = !!cookie && cookie.expires > Date.now() / 1000 + 300 * 24 * 60 * 60;
    record(
      'cookie 為一年期而非 session',
      persistent,
      cookie ? `${Math.round((cookie.expires - Date.now() / 1000) / 86400)} 天` : '缺少 cookie',
    );
    record(
      'cookie 為 HttpOnly、SameSite=Lax',
      !!cookie && cookie.httpOnly && cookie.sameSite === 'Lax',
      cookie ? `${cookie.httpOnly} / ${cookie.sameSite}` : '缺少 cookie',
    );
    await page.screenshot({ path: path.join(output, 'home.png'), fullPage: true });

    await page.click('button[data-view="nodes"]');
    await page.waitForTimeout(800);
    const remoteRecent = await page.locator('.recent-logins').innerText();
    record(
      'LAN 頁面也顯示最近登入與來源',
      /最近登入/.test(remoteRecent) && /成功/.test(remoteRecent) && /(\d{1,3}\.){3}\d{1,3}/.test(remoteRecent),
      remoteRecent.replace(/\s+/g, ' '),
    );
    await page.screenshot({ path: path.join(output, 'lan-recent-logins.png'), fullPage: true });

    const external = await context.newPage();
    await external.setContent(`<a id="open" href="${url}">開啟儀表板</a>`);
    await external.click('#open');
    await external.waitForSelector('#heading', { timeout: 10000 });
    record('從外部連結開啟仍保留登入', (await external.textContent('#heading')).includes('任務與成果'), 'SameSite=Lax');
    await external.close();

    const local = await context.newPage();
    await local.goto(loopbackUrl, { waitUntil: 'networkidle' });
    await local.click('button[data-view="nodes"]');
    await local.waitForTimeout(800);
    const recent = await local.locator('.recent-logins').innerText();
    record(
      '本機頁面顯示最近登入與來源',
      /最近登入/.test(recent) && /成功/.test(recent) && /(\d{1,3}\.){3}\d{1,3}/.test(recent),
      recent.replace(/\s+/g, ' '),
    );
    // 截圖前遮蔽 LAN 網址中的 token。
    await local.evaluate(() => {
      const input = document.querySelector('.lan-url');
      if (input) input.value = input.value.replace(/\?token=.*/, '?token=…');
    });
    await local.screenshot({ path: path.join(output, 'recent-logins.png'), fullPage: true });

    const state = await context.storageState();
    const restarted = await browser.newContext({ storageState: state, viewport: { width, height } });
    const second = await restarted.newPage();
    await second.goto(url, { waitUntil: 'networkidle' });
    await second.waitForSelector('#heading', { timeout: 10000 });
    record(
      '帶回 cookie 的新 context 不需再登入',
      (await second.textContent('#heading')).includes('任務與成果'),
      '直接進首頁',
    );
    await second.screenshot({ path: path.join(output, 'restarted.png'), fullPage: true });
    await restarted.close();

    fs.writeFileSync(
      path.join(output, 'observations.json'),
      JSON.stringify(
        {
          url,
          width,
          height,
          checkedAt: new Date().toISOString(),
          checks,
          cookie: cookie
            ? {
                name: cookie.name,
                httpOnly: cookie.httpOnly,
                sameSite: cookie.sameSite,
                secure: cookie.secure,
                days: Math.round((cookie.expires - Date.now() / 1000) / 86400),
              }
            : null,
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
    await context.close();
  } catch (error) {
    console.error(`檢查失敗：${error.message}`);
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
})();
