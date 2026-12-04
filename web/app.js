/** 本機唯讀觀測台；所有任務文字以 textContent 呈現。 */
const $ = (selector) => document.querySelector(selector);
const state = { tasks: [], selected: null, detail: null, busy: false, lanNotice: '' };
const statuses = {
  succeeded: ['✓ 執行成功', 'good'],
  failed: ['× 執行失敗', 'bad'],
  timed_out: ['◷ 執行逾時', 'wait'],
  running: ['◌ 執行中', 'wait'],
};
const date = (value) => (value ? new Date(value).toLocaleString('zh-TW', { hour12: false }) : '尚無讀值');
const bytes = (value) => (typeof value === 'number' ? `${(value / 1024 ** 3).toFixed(2)} GiB` : '未知');
const STATUS_MS = 3000; // 設備狀態只讀記憶體快照，比任務索引更頻繁同步。
const clock = (value) =>
  value ? new Date(value).toLocaleTimeString('zh-TW', { hour12: false }) : '尚無讀值';
function timezoneLabel() {
  const offset = -new Date().getTimezoneOffset();
  const sign = offset >= 0 ? '+' : '-';
  const hours = String(Math.floor(Math.abs(offset) / 60)).padStart(2, '0');
  const minutes = String(Math.abs(offset) % 60).padStart(2, '0');
  return `畫面時間：本地 UTC${sign}${hours}:${minutes}`;
}
const shortVersion = (version) =>
  version?.commit ? `${version.commit.slice(0, 7)}${version.dirty ? ' · dirty' : ''}` : '未知';
const sameVersion = (a, b) => !!a && !!b && a.commit === b.commit && !!a.dirty === !!b.dirty;
const versionNote = (version) =>
  version?.commit
    ? `${shortVersion(version)}（${version.source || 'unknown'}）${version.release_id ? ` · release ${version.release_id}` : ''}${version.protocol_version ? ` · 協定 ${version.protocol_version}` : ''}`
    : '未知（後端未回報）';
function relative(value, zero = '即將') {
  if (!value) return '—';
  const seconds = Math.round((new Date(value) - Date.now()) / 1000);
  return seconds > 0 ? `${seconds} 秒後` : zero;
}
function countdown(value, zero) {
  const span = el('span');
  span.dataset.countdown = value;
  span.dataset.zero = zero || '即將';
  span.textContent = relative(value, span.dataset.zero);
  return span;
}
function tickCountdowns() {
  for (const node of document.querySelectorAll('[data-countdown]'))
    node.textContent = relative(node.dataset.countdown, node.dataset.zero);
}
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function badge(status) {
  const [label, tone] = statuses[status] || ['? 狀態未知', ''];
  return el('span', label, `badge ${tone}`);
}
function fact(label, value) {
  const node = el('div', undefined, 'fact');
  node.append(el('span', label), el('strong', value ?? '未知'));
  return node;
}
async function get(url) {
  const response = await fetch(url);
  if (!response.ok) throw Error(`讀取失敗（HTTP ${response.status}）`);
  return response.json();
}

function renderList() {
  const query = $('#search').value.trim().toLowerCase(),
    filter = $('#filter').value;
  const tasks = state.tasks.filter(
    (t) =>
      (filter === 'all' || t.status === filter) &&
      `${t.id} ${t.kind} ${t.case || ''} ${t.node}`.toLowerCase().includes(query),
  );
  $('#count').textContent = `${tasks.length} 筆`;
  const list = $('#task-list');
  list.replaceChildren();
  if (!tasks.length) list.append(el('div', '沒有符合條件的任務。', 'empty'));
  for (const task of tasks) {
    const row = el('button', undefined, `task ${task.id === state.selected ? 'selected' : ''}`);
    row.setAttribute('aria-pressed', task.id === state.selected ? 'true' : 'false');
    const title = el('div', undefined, 'task-title');
    title.append(el('span', task.case || task.kind), badge(task.status));
    row.append(
      title,
      el(
        'div',
        `${task.kind} · ${task.node} · ${task.duration == null ? '耗時未記錄' : task.duration + ' 秒'}`,
        'task-meta',
      ),
      el('div', task.id, 'task-id'),
    );
    row.addEventListener('click', () => selectTask(task.id));
    list.append(row);
  }
}

async function selectTask(id) {
  state.selected = id;
  renderList();
  try {
    const detail = await get(`/api/tasks/${id}`);
    if (state.selected !== id) return;
    state.detail = detail;
    renderDetail(detail);
  } catch (error) {
    $('#detail').replaceChildren(el('div', error.message, 'empty'));
  }
}

function renderDetail(task) {
  const panel = $('#detail');
  panel.replaceChildren();
  const head = el('div', undefined, 'detail-head');
  head.append(el('h2', task.case || task.kind), badge(task.status));
  panel.append(head, el('div', task.id, 'detail-id'));
  const facts = el('div', undefined, 'facts');
  facts.append(
    fact('執行節點', task.node),
    fact('退出碼', task.exit_code),
    fact('驗收紀錄', task.acceptance === 'recorded' ? '已收錄（詳見品質報告）' : '未記錄'),
    fact('人工觀看', '尚未記錄'),
  );
  panel.append(facts);
  if (task.status === 'failed' && task.acceptance === 'recorded')
    panel.append(el('p', '這筆執行失敗也收錄於驗收紀錄；可能是預期反例，請核對案例與退出碼。', 'callout'));
  const purpose = {
    'clip.render25d': '靜圖經子像素取景運鏡，逐幀編碼為影片；未生成新角色或動作。',
    'clip.encode': '將既有影格序列編碼為影片，並檢查解碼後規格。',
    'qa.frame': '核對圖片來源雜湊、解碼尺寸與預期尺寸。',
    'qa.sequence': '檢查序列尺寸、幀數、相鄰差值、空白幀與黑邊。',
  };
  panel.append(
    el('h3', '這筆任務做了什麼'),
    el('p', purpose[task.kind] || '舊紀錄未包含用途說明，請查看原始結果與日誌。', 'muted'),
  );
  if (task.files.video) {
    const video = el('video');
    video.controls = true;
    video.preload = 'metadata';
    video.src = task.files.video;
    panel.append(video);
  } else panel.append(el('p', '此紀錄沒有可直接預覽的影片；可下載原始產物。', 'muted'));
  const downloads = el('div', undefined, 'downloads');
  for (const [key, label] of Object.entries({
    video: '成片 MP4',
    artifact: '原始產物',
    log: '完整日誌',
    result: '執行結果',
    clip: '成片報告',
    qa: '品質報告',
  }))
    if (task.files[key]) {
      const link = el('a', label);
      link.href = task.files[key];
      link.setAttribute('download', '');
      downloads.append(link);
    }
  panel.append(downloads);
  if (task.error || task.cleanup_error)
    panel.append(el('p', [task.error, task.cleanup_error].filter(Boolean).join('\n'), 'callout'));
  if (Object.keys(task.report || {}).length) {
    panel.append(el('h3', '產物與品質'));
    const report = el('pre', JSON.stringify(task.qa || task.report, null, 2));
    panel.append(report);
  }
  panel.append(
    el('h3', '執行日誌'),
    el('p', task.log_note, 'muted'),
    el('pre', task.log === null ? '日誌不存在或不在允許的資料範圍。' : task.log || '日誌為空。'),
  );
  const raw = el('details');
  raw.append(
    el('summary', '原始結果與來源'),
    el('p', `${task.root} / ${task.source}`, 'scope'),
    el(
      'p',
      `紀錄檔更新：${date(task.recorded_at)} · 已合併 ${task.copies} 份副本（非任務執行次數）`,
      'muted',
    ),
    el('pre', JSON.stringify(task.raw, null, 2)),
  );
  panel.append(raw);
}

function metric(label, value, percent) {
  const box = el('div', undefined, 'metric');
  const line = el('div', undefined, 'metric-label');
  line.append(el('span', label), el('span', value));
  box.append(line);
  if (Number.isFinite(percent)) {
    const bar = el('progress');
    bar.max = 100;
    bar.value = Math.min(100, Math.max(0, percent));
    bar.setAttribute('aria-label', label);
    box.append(bar);
  }
  return box;
}
function renderNodes(snapshot) {
  if (snapshot.sample_seconds)
    $('#cadence').textContent =
      `設備狀態每 ${STATUS_MS / 1000} 秒同步 · worker 每 ${snapshot.sample_seconds} 秒取樣 · 僅涵蓋已索引資料`;
  const localVersion = snapshot.local_version;
  // 狀態每 3 秒重繪，保留已展開的診斷面板，避免使用者閱讀時被收合。
  const expanded = new Set(
    [...document.querySelectorAll('#nodes .node')]
      .filter((card) => card.querySelector('details[open]'))
      .map((card) => card.querySelector('h2').textContent),
  );
  const nodes = $('#nodes');
  nodes.replaceChildren();
  const local = snapshot.local,
    card = el('section', undefined, 'panel node');
  const head = el('div', undefined, 'node-header');
  head.append(el('h2', local?.name || '本機設備'), el('span', '本機 Windows / 主機', 'badge'));
  card.append(head);
  const server = snapshot.server;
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
    if (server.lan_url) {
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
          state.lanNotice || '其他裝置開啟此網址一次後改用 cookie；不要把網址留在共用訊息中。',
          state.lanNotice ? 'callout' : 'muted',
        ),
      );
      card.append(lan);
    }
  }
  card.append(el('p', 'GPU、溫度：尚未接入；不以 0 代替未知。', 'muted'));
  nodes.append(card);
  for (const [peer, node] of Object.entries(snapshot.peers)) {
    const card = el('section', undefined, 'panel node'),
      head = el('div', undefined, 'node-header');
    const pending = !node.checked_at,
      stale = !pending && (node.state !== 'online' || Date.now() - new Date(node.last_success) > 30000);
    head.append(
      el('h2', peer),
      el(
        'span',
        pending ? '等待首次取樣' : stale ? '連線／資料未知' : 'SSH 診斷正常',
        `badge ${pending || stale ? 'wait' : 'good'}`,
      ),
    );
    card.append(head);
    if (pending) card.append(el('p', '尚未排定取樣。', 'muted'));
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
    if (node.error) card.append(el('p', node.error, 'callout'));
    const data = node.data;
    if (data) {
      const facts = el('div', undefined, 'facts');
      facts.append(
        fact('接單', stale ? '未知（下列為最後有效讀值）' : data.admission.accepting ? '可接單' : '暫停接單'),
        fact('原因', data.admission.reason || '無'),
        fact(stale ? '名額（最後讀值）' : '可用名額', data.available),
        fact('執行中任務', data.active_task?.task_id || '未回報活動任務'),
      );
      card.append(facts);
      const workerVersion = data.worker_version;
      card.append(el('p', `worker 版本 ${versionNote(workerVersion)}`, 'muted'));
      if (!workerVersion?.commit)
        card.append(el('p', 'worker 未回報版本；可能是尚未更新到支援版本回報的後端。', 'callout'));
      else if (localVersion?.commit && workerVersion.commit !== localVersion.commit)
        card.append(
          el(
            'p',
            `版本與本機不同：本機 ${shortVersion(localVersion)}，worker ${shortVersion(workerVersion)}。`,
            'callout',
          ),
        );
      else if (localVersion?.dirty)
        card.append(
          el('p', 'commit 相同，但本機有未提交的 scripts／schemas 變更；worker 未必包含。', 'callout'),
        );
      const workerProtocol = workerVersion?.protocol_version;
      const dashboardProtocol = server?.protocol_version;
      if (workerVersion && !workerProtocol)
        card.append(el('p', 'worker 未回報協定版本；可能是舊版後端，需更新。', 'callout'));
      else if (workerProtocol && dashboardProtocol && workerProtocol !== dashboardProtocol)
        card.append(
          el('p', `協定不同：dashboard ${dashboardProtocol}，worker ${workerProtocol}。`, 'callout'),
        );
      const runtime = data.runtime;
      if (runtime)
        card.append(
          el(
            'p',
            `診斷：${runtime.containerized ? '容器內' : '主機原生'} · Python ${runtime.python} · ${runtime.hostname}（${runtime.machine}）· PID ${runtime.pid}（本次請求）`,
            'muted',
          ),
        );
      const service = data.monitor_service;
      if (service) {
        const since = service.since
          ? service.since.includes('T')
            ? date(service.since)
            : service.since
          : null;
        card.append(
          el(
            'p',
            `監看服務：${service.state}${service.pid ? ` · PID ${service.pid}` : ''}${since ? ` · 自 ${since}` : ''}`,
            'muted',
          ),
        );
      }
      if (data.active_task?.task_id)
        card.append(el('p', `建構：Docker 容器 openbuildnet-${data.active_task.task_id}`, 'muted'));
      const memory = data.resources?.memory;
      card.append(metric('可用 RAM', bytes(memory?.available_bytes)));
      for (const [scope, pool] of Object.entries(data.resource_pools || {})) {
        card.append(
          el('h3', pool.resources.join(' / ')),
          el(
            'p',
            `有效可派工容量 ${bytes(pool.effective_available_bytes)} · 已保留 ${bytes(pool.reserved_bytes)}`,
            'muted',
          ),
        );
      }
      const raw = el('details');
      raw.open = expanded.has(peer);
      raw.append(el('summary', '完整 worker 診斷'), el('pre', JSON.stringify(data, null, 2)));
      card.append(raw);
    } else card.append(el('p', '尚未取得 worker 診斷。', 'muted'));
    nodes.append(card);
  }
  if (!Object.keys(snapshot.peers).length)
    nodes.append(
      el('p', '未設定遠端節點；在 config/dashboard.toml 加入 peers，或啟動時使用 --peer。', 'callout'),
    );
}

async function refreshStatus() {
  try {
    renderNodes(await get('/api/status'));
  } catch (error) {
    $('#notice').textContent = `${error.message}。設備狀態保留上次顯示，不能視為最新。`;
  }
}

async function refresh() {
  if (state.busy) return;
  state.busy = true;
  $('#refresh').disabled = true;
  try {
    const [data, status] = await Promise.all([get('/api/tasks'), get('/api/status')]);
    state.tasks = data.tasks;
    $('#notice').textContent = '';
    $('#updated').textContent = `畫面讀取 ${clock(new Date().toISOString())}`;
    const totals = [
      ['已索引任務', data.tasks.length, '依任務 ID 合併副本'],
      ['執行成功', data.tasks.filter((t) => t.status === 'succeeded').length, '不等同人工品質驗收'],
      [
        '執行失敗／逾時',
        data.tasks.filter((t) => ['failed', 'timed_out'].includes(t.status)).length,
        '包含預期反例',
      ],
      ['執行中紀錄', data.tasks.filter((t) => t.status === 'running').length, '須搭配設備診斷核對'],
    ];
    $('#stats').replaceChildren(
      ...totals.map(([label, count, note]) => {
        const node = el('div', undefined, 'stat');
        node.append(el('span', label), el('strong', String(count)), el('small', note));
        return node;
      }),
    );
    $('#scope').textContent =
      `範圍：${data.roots.join('；')}。僅含本機已保存紀錄，未下載的遠端歷史不在此列。略過 ${data.invalid_records} 筆無效紀錄。`;
    renderList();
    renderNodes(status);
    if (!state.selected && data.tasks.length)
      await selectTask(data.tasks.find((t) => t.files.video)?.id || data.tasks[0].id);
  } catch (error) {
    $('#notice').textContent = `${error.message}。畫面保留上次資料，不能視為最新狀態。`;
  } finally {
    state.busy = false;
    $('#refresh').disabled = false;
  }
}
$('#search').addEventListener('input', renderList);
$('#filter').addEventListener('change', renderList);
$('#refresh').addEventListener('click', refresh);
for (const button of document.querySelectorAll('[data-view]'))
  button.addEventListener('click', () => {
    for (const other of document.querySelectorAll('[data-view]'))
      other.classList.toggle('active', other === button);
    $('#tasks-view').hidden = button.dataset.view !== 'tasks';
    $('#nodes-view').hidden = button.dataset.view !== 'nodes';
    $('#heading').textContent = button.dataset.view === 'tasks' ? '任務與成果' : '設備監控';
  });
$('#timezone').textContent = timezoneLabel();
refresh();
setInterval(refresh, 15000);
setInterval(refreshStatus, STATUS_MS);
setInterval(tickCountdowns, 1000);
