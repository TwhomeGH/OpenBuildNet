import { $, countdown, el, fact, metric } from './dom.js';
import { bytes, clock, date, sameVersion, sameWorkerVersion, shortVersion, versionNote } from './format.js';
import { postJson } from './api.js';
import { STATUS_MS, state } from './state.js';

/** 設備卡片：本機、worker、LAN 存取與版本相容性。 */

/**
 * 依 /api/status 快照重繪本機與 worker 卡片。
 * @param {import('./types.js').StatusSnapshot} snapshot
 * @returns {void}
 */
export function renderNodes(snapshot) {
  if (snapshot.sample_seconds)
    $('#cadence').textContent =
      `設備狀態每 ${STATUS_MS / 1000} 秒同步 · worker 每 ${snapshot.sample_seconds} 秒取樣 · 僅涵蓋已索引資料`;
  // 狀態每 3 秒重繪，保留已展開的診斷面板，避免使用者閱讀時被收合。
  const expanded = new Set(
    [...document.querySelectorAll('#nodes .node')]
      .filter((card) => card.querySelector('details[open]'))
      .map((card) => card.querySelector('h2').textContent),
  );
  const nodes = $('#nodes');
  nodes.replaceChildren(renderLocalCard(snapshot));
  for (const [peer, node] of Object.entries(snapshot.peers)) {
    nodes.append(renderWorkerCard(peer, node, snapshot, expanded));
  }
  if (!Object.keys(snapshot.peers).length)
    nodes.append(
      el('p', '未設定遠端節點；在 config/dashboard.toml 加入 peers，或啟動時使用 --peer。', 'callout'),
    );
}

function renderLocalCard(snapshot) {
  const local = snapshot.local;
  const localVersion = snapshot.local_version;
  const server = snapshot.server;
  const card = el('section', undefined, 'panel node');
  const head = el('div', undefined, 'node-header');
  head.append(el('h2', local?.name || '本機設備'), el('span', '本機 Windows / 主機', 'badge'));
  card.append(head);
  if (local) {
    const stale = Date.now() - new Date(local.measured_at) > 20000;
    card.append(
      el('p', `${stale ? '讀值已過期 · ' : ''}${date(local.measured_at)}`, 'muted'),
      metric('CPU', `${local.cpu_percent}%`, local.cpu_percent),
      metric(
        '可用 RAM',
        `${bytes(local.memory_available)} / ${bytes(local.memory_total)}`,
        100 * (1 - local.memory_available / local.memory_total),
      ),
      metric(
        '專案磁碟剩餘',
        `${bytes(local.disk_free)} / ${bytes(local.disk_total)}`,
        100 * (1 - local.disk_free / local.disk_total),
      ),
      el(
        'p',
        `${local.source} · CPU 取樣 ${local.interval_seconds} 秒 · 本機版本 ${shortVersion(server?.version_at_start || localVersion)} · 協定 ${server?.protocol_version ?? '未知'}`,
        'muted',
      ),
    );
  } else card.append(el('p', '等待本機取樣。', 'muted'));
  if (server) {
    card.append(
      el(
        'p',
        `PID ${server.pid} · 啟動 ${clock(server.started_at)} · http://${server.host}:${server.port}${server.lan ? '（LAN · 需 token）' : ''}`,
        'muted',
      ),
      el('p', `Python ${server.python} · ${server.script}`, 'muted'),
    );
    if (!sameVersion(server.version_at_start, server.version_on_disk))
      card.append(
        el(
          'p',
          `本機程式已更新（磁碟 ${shortVersion(server.version_on_disk)}），重啟 dashboard 才會套用。`,
          'callout',
        ),
      );
    if (server.lan_url) card.append(renderLanAccess(server));
    if (server.lan && Array.isArray(server.recent_logins)) card.append(renderRecentLogins(server));
  }
  card.append(el('p', 'GPU、溫度：尚未接入；不以 0 代替未知。', 'muted'));
  return card;
}

function renderLanAccess(server) {
  const lan = el('div', undefined, 'lan-access');
  lan.append(el('h3', 'LAN 存取'));
  const input = el('input');
  input.type = 'text';
  input.readOnly = true;
  input.value = server.lan_url;
  input.className = 'lan-url';
  input.setAttribute('aria-label', 'LAN 連線網址');
  input.addEventListener('focus', () => input.select());
  const copy = el('button', '複製網址');
  copy.type = 'button';
  copy.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(input.value);
    } catch {
      input.select();
      document.execCommand('copy');
    }
    copy.textContent = '已複製';
    setTimeout(() => {
      copy.textContent = '複製網址';
    }, 1500);
  });
  lan.append(input, copy);
  const loginUrl = new URL('/login', server.lan_url).toString();
  lan.append(el('p', `cookie 遺失時開 ${loginUrl} 重新輸入 token。`, 'muted'));
  if (server.token_managed) {
    const rotate = el('button', '重新產生 token');
    rotate.type = 'button';
    rotate.addEventListener('click', async () => {
      if (!confirm('重新產生後，其他裝置的 cookie 會立即失效，需要用新網址重新開啟。')) return;
      rotate.disabled = true;
      try {
        const response = await fetch('/api/token/rotate', { method: 'POST' });
        if (!response.ok) throw Error(`HTTP ${response.status}`);
        const data = await response.json();
        input.value = data.url;
        state.lanNotice = '已重新產生；其他裝置需用新網址重新開啟。';
        setTimeout(() => {
          state.lanNotice = '';
        }, 10000);
      } catch (error) {
        state.lanNotice = `重新產生失敗：${error.message}`;
      } finally {
        rotate.disabled = false;
      }
    });
    lan.append(rotate);
  } else lan.append(el('p', 'token 由 --token／環境變數管理，頁面不提供重新產生。', 'muted'));
  lan.append(
    el(
      'p',
      state.lanNotice || '其他裝置開啟此網址一次後會保留 cookie；不要把網址留在共用訊息中。',
      state.lanNotice ? 'callout' : 'muted',
    ),
  );
  return lan;
}

/** 顯示最近登入；所有已授權來源（含 LAN）都可看到。 */
function renderRecentLogins(server) {
  const block = el('div', undefined, 'recent-logins');
  block.append(el('h4', '最近登入'));
  const logins = server.recent_logins || [];
  if (!logins.length) {
    block.append(el('p', '尚無登入紀錄。', 'muted'));
    return block;
  }
  for (const item of logins) {
    block.append(
      el(
        'div',
        `${date(item.ts)} · ${item.outcome === 'success' ? '成功' : '失敗'} · ${item.source_ip}`,
        'recent-login',
      ),
    );
  }
  return block;
}

function renderWorkerCard(peer, node, snapshot, expanded) {
  const localVersion = snapshot.local_version;
  const server = snapshot.server;
  const card = el('section', undefined, 'panel node');
  const head = el('div', undefined, 'node-header');
  const maintenance = node.state === 'maintenance';
  const pending = !node.checked_at && !maintenance;
  const stale =
    !pending && !maintenance && (node.state !== 'online' || Date.now() - new Date(node.last_success) > 30000);
  head.append(
    el('h2', peer),
    el(
      'span',
      maintenance
        ? '維護中（暫停取樣）'
        : pending
          ? '等待首次取樣'
          : stale
            ? '連線／資料未知'
            : 'SSH 診斷正常',
      `badge ${maintenance || pending || stale ? 'wait' : 'good'}`,
    ),
  );
  card.append(head);
  if (pending) card.append(el('p', '尚未排定取樣。', 'muted'));
  else if (maintenance)
    card.append(
      el(
        'p',
        node.maintenance_until
          ? `維護中，暫停 SSH 取樣（至 ${date(node.maintenance_until)}）。`
          : '維護中，暫停 SSH 取樣。',
        'muted',
      ),
    );
  else {
    const line = el('p', undefined, 'muted');
    if (node.checking) line.append(`${clock(node.checked_at)} 取樣中…，完成後更新讀值。`);
    else if (node.state === 'unknown')
      line.append(
        `${clock(node.checked_at)} 取樣失敗 · 連續 ${node.failures} 次 · `,
        countdown(node.next_check_at, '即將'),
        '重試',
      );
    else line.append('下次取樣 ', countdown(node.next_check_at), `（${clock(node.next_check_at)}）`);
    card.append(line);
  }
  card.append(el('p', `最後有效：${date(node.last_success)}`, 'muted'));
  card.append(renderMaintenanceAction(peer, node, snapshot));
  if (node.error) card.append(el('p', node.error, 'callout'));
  const data = node.data;
  if (data) {
    card.append(renderWorkerFacts(data, stale || maintenance));
    card.append(el('p', `worker 版本 ${versionNote(data.worker_version)}`, 'muted'));
    const notes = renderCompatibility(data, localVersion, server);
    if (notes.length) card.append(...notes);
    card.append(...renderWorkerRuntime(data));
    card.append(...renderWorkerResources(data));
    card.append(renderWorkerRaw(data, expanded.has(peer)));
  } else card.append(el('p', '尚未取得 worker 診斷。', 'muted'));
  return card;
}

function renderMaintenanceAction(peer, node, snapshot) {
  const active = node.state === 'maintenance';
  const button = el('button', active ? '恢復取樣' : '設為維護', 'node-action');
  button.type = 'button';
  button.addEventListener('click', async () => {
    const enable = !active;
    if (!confirm(enable ? `暫停 ${peer} 的 SSH 取樣？` : `恢復 ${peer} 的 SSH 取樣？`)) return;
    button.disabled = true;
    try {
      const data = await postJson('/api/maintenance', { peer, enabled: enable });
      if (data?.peer) Object.assign(node, data.peer);
      $('#notice').textContent = '';
      renderNodes(snapshot);
    } catch (error) {
      $('#notice').textContent = `切換 ${peer} 維護狀態失敗：${error.message}`;
      button.disabled = false;
    }
  });
  return button;
}

function renderWorkerFacts(data, stale) {
  const facts = el('div', undefined, 'facts');
  facts.append(
    fact('接單', stale ? '未知（下列為最後有效讀值）' : data.admission.accepting ? '可接單' : '暫停接單'),
    fact('原因', data.admission.reason || '無'),
    fact(stale ? '名額（最後讀值）' : '可用名額', data.available),
    fact('執行中任務', data.active_task?.task_id || '未回報活動任務'),
  );
  return facts;
}

function renderCompatibility(data, localVersion, server) {
  const notes = [];
  const workerVersion = data.worker_version;
  const contentKnown = !!(localVersion?.content_sha256 && workerVersion?.content_sha256);
  const sameContent = contentKnown && localVersion.content_sha256 === workerVersion.content_sha256;
  if (!workerVersion?.commit)
    notes.push(el('p', 'worker 未回報版本；可能是尚未更新到支援版本回報的後端。', 'callout'));
  else if (localVersion?.commit && !sameWorkerVersion(localVersion, workerVersion)) {
    if (contentKnown)
      notes.push(
        el(
          'p',
          `worker 程式內容不同：本機 ${localVersion.content_sha256.slice(0, 12)}，worker ${workerVersion.content_sha256.slice(0, 12)}。`,
          'callout',
        ),
      );
    else
      notes.push(
        el(
          'p',
          `版本與本機不同：本機 ${shortVersion(localVersion)}，worker ${shortVersion(workerVersion)}。`,
          'callout',
        ),
      );
  } else if (sameContent && localVersion.commit !== workerVersion.commit) {
    notes.push(el('p', 'worker 程式內容一致；本機 commit 較新，差異不含 worker 程式。', 'muted'));
  } else if (localVersion?.dirty) {
    notes.push(
      el(
        'p',
        sameContent
          ? '本機有未提交變更，但 worker 程式內容一致。'
          : 'commit 相同，但本機有未提交的 scripts／schemas 變更；worker 未必包含。',
        sameContent ? 'muted' : 'callout',
      ),
    );
  }
  const workerProtocol = workerVersion?.protocol_version;
  const dashboardProtocol = server?.protocol_version;
  if (workerVersion && !workerProtocol)
    notes.push(el('p', 'worker 未回報協定版本；可能是舊版後端，需更新。', 'callout'));
  else if (workerProtocol && dashboardProtocol && workerProtocol !== dashboardProtocol)
    notes.push(el('p', `協定不同：dashboard ${dashboardProtocol}，worker ${workerProtocol}。`, 'callout'));
  return notes;
}

function renderWorkerRuntime(data) {
  const lines = [];
  const runtime = data.runtime;
  if (runtime)
    lines.push(
      el(
        'p',
        `診斷：${runtime.containerized ? '容器內' : '主機原生'} · Python ${runtime.python} · ${runtime.hostname}（${runtime.machine}）· PID ${runtime.pid}（本次請求）`,
        'muted',
      ),
    );
  const service = data.monitor_service;
  if (service) {
    const since = service.since ? (service.since.includes('T') ? date(service.since) : service.since) : null;
    lines.push(
      el(
        'p',
        `監看服務：${service.state}${service.pid ? ` · PID ${service.pid}` : ''}${since ? ` · 自 ${since}` : ''}`,
        'muted',
      ),
    );
  }
  if (data.active_task?.task_id)
    lines.push(el('p', `建構：Docker 容器 openbuildnet-${data.active_task.task_id}`, 'muted'));
  return lines;
}

function renderWorkerResources(data) {
  const nodes = [];
  const memory = data.resources?.memory;
  nodes.push(metric('可用 RAM', bytes(memory?.available_bytes)));
  for (const pool of Object.values(data.resource_pools || {})) {
    nodes.push(
      el('h3', pool.resources.join(' / ')),
      el(
        'p',
        `有效可派工容量 ${bytes(pool.effective_available_bytes)} · 已保留 ${bytes(pool.reserved_bytes)}`,
        'muted',
      ),
    );
  }
  return nodes;
}

function renderWorkerRaw(data, open) {
  const raw = el('details');
  raw.open = open;
  raw.append(el('summary', '完整 worker 診斷'), el('pre', JSON.stringify(data, null, 2)));
  return raw;
}
