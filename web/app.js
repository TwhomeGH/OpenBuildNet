import { get, postJson } from './js/api.js';
import { $, el, tickCountdowns } from './js/dom.js';
import { clock, timezoneLabel } from './js/format.js';
import { renderHistoryView } from './js/history.js';
import { renderNodes } from './js/nodes.js';
import { renderOverview } from './js/overview.js';
import { state, STATUS_MS } from './js/state.js';
import { renderList, selectTask } from './js/tasks.js';

/** 任務摘要：只由 refresh 的資料餵入，保留原本的統計口徑。 */
function renderStats(tasks) {
  const totals = [
    ['已索引任務', tasks.length, '依任務 ID 合併副本'],
    ['執行成功', tasks.filter((t) => t.status === 'succeeded').length, '不等同人工品質驗收'],
    [
      '執行失敗／逾時',
      tasks.filter((t) => ['failed', 'timed_out'].includes(t.status)).length,
      '包含預期反例',
    ],
    ['執行中紀錄', tasks.filter((t) => t.status === 'running').length, '須搭配設備診斷核對'],
  ];
  $('#stats').replaceChildren(
    ...totals.map(([label, count, note]) => {
      const node = el('div', undefined, 'stat');
      node.append(el('span', label), el('strong', String(count)), el('small', note));
      return node;
    }),
  );
}

async function refreshStatus() {
  try {
    const status = await get('/api/status');
    state.snapshot = status;
    renderNodes(status);
    renderOverview(status, state.tasks);
    if (!$('#history-view').hidden) void renderHistoryView(status, state.tasks);
  } catch (error) {
    $('#notice').textContent = `${error.message}。設備狀態保留上次顯示，不能視為最新。`;
  }
}

async function refresh() {
  if (!$('#previews-view').hidden) void refreshPreviews();
  if (state.busy) return;
  state.busy = true;
  $('#refresh').disabled = true;
  try {
    const [data, status] = await Promise.all([get('/api/tasks'), get('/api/status')]);
    state.tasks = data.tasks;
    state.snapshot = status;
    $('#notice').textContent = '';
    $('#updated').textContent = `畫面讀取 ${clock(new Date().toISOString())}`;
    renderStats(data.tasks);
    $('#scope').textContent =
      `範圍：${data.roots.join('；')}。僅含本機已保存紀錄，未下載的遠端歷史不在此列。略過 ${data.invalid_records} 筆無效紀錄。`;
    renderList();
    renderNodes(status);
    renderOverview(status, data.tasks);
    if (!$('#history-view').hidden) void renderHistoryView(status, data.tasks);
    if (!state.selected && data.tasks.length)
      await selectTask(data.tasks.find((t) => t.files.video)?.id || data.tasks[0].id);
  } catch (error) {
    $('#notice').textContent = `${error.message}。畫面保留上次資料，不能視為最新狀態。`;
  } finally {
    state.busy = false;
    $('#refresh').disabled = false;
  }
}

async function refreshPreviews() {
  const list = $('#preview-list');
  try {
    const data = await get('/api/build-previews');
    $('#pair-preview').disabled = !data.lan;
    $('#revoke-preview').disabled = !data.lan;
    $('#preview-session').textContent = data.session_seconds > 0
      ? '開發預覽已連線 · 剩餘約 ' + Math.ceil(data.session_seconds / 60) + ' 分鐘'
      : '沒有開發工作階段';
    if (data.session_seconds > 0) {
      clearTimeout(expiry);
      $('#preview-code').textContent = '';
    }
    if (!data.lan) $('#preview-code').textContent = '請以 LAN 模式啟動 Dashboard';
    const cards = data.items.map((item) => {
      const card = el('article', undefined, 'panel preview-card');
      const header = el('div', undefined, 'panel-heading');
      header.append(el('h2', item.workspace + ' / ' + item.case), el('span', clock(item.received_at), 'muted'));
      card.append(header, el('small', item.configuration + ' · ' + item.source_run_id, 'muted'));
      const stages = el('div', undefined, 'preview-stages');
      item.layers.forEach((layer, index) => {
        if (index) stages.append(el('span', '→'));
        const group = el('div');
        for (const target of layer) group.append(el('strong', target));
        stages.append(group);
      });
      card.append(stages, el('small', '同層目標互不相依。未分配設備，未執行編譯或測試。', 'muted'));
      return card;
    });
    list.replaceChildren(...(cards.length ? cards : [el('p', '尚未收到預覽需求。', 'muted')]));
  } catch (error) {
    list.textContent = error.message;
  }
}

let expiry;
$('#revoke-preview').addEventListener('click', async () => {
  try {
    await postJson('/api/build-previews/pair', {mode: 'revoke'});
    clearTimeout(expiry);
    $('#preview-code').textContent = '已撤銷';
    void refreshPreviews();
  } catch (error) {
    $('#preview-code').textContent = error.message;
  }
});
$('#pair-preview').addEventListener('click', async () => {
  const output = $('#preview-code');
  clearTimeout(expiry);
  try {
    const dev = $('#preview-mode').value === 'development';
    const pair = await postJson('/api/build-previews/pair', dev ? {mode: 'development'} : {});
    $('#preview-session').textContent = dev ? '等待首次配對' : '單次提交';
    output.replaceChildren(el('span', new URL(pair.address).host + '  ·  '), el('strong', pair.code));
    expiry = setTimeout(() => { output.textContent = '配對碼已過期'; }, 300000);
  } catch (error) {
    output.textContent = error.message;
  }
});

function bindNavigation() {
  const headings = {
    tasks: '任務與成果',
    overview: '全局總覽',
    nodes: '設備監控',
    history: '派工歷史',
    previews: '建構預覽',
  };
  for (const button of document.querySelectorAll('[data-view]'))
    button.addEventListener('click', () => {
      const view = button.dataset.view;
      for (const other of document.querySelectorAll('[data-view]'))
        other.classList.toggle('active', other === button);
      $('#tasks-view').hidden = view !== 'tasks';
      $('#overview-view').hidden = view !== 'overview';
      $('#nodes-view').hidden = view !== 'nodes';
      $('#history-view').hidden = view !== 'history';
      $('#previews-view').hidden = view !== 'previews';
      if (view === 'history') void renderHistoryView(state.snapshot, state.tasks, true);
      if (view === 'previews') void refreshPreviews();
      $('#heading').textContent = headings[view] || '任務與成果';
    });
}

$('#search').addEventListener('input', renderList);
$('#filter').addEventListener('change', renderList);
$('#refresh').addEventListener('click', refresh);
bindNavigation();
$('#timezone').textContent = timezoneLabel();
refresh();
setInterval(refresh, 15000);
setInterval(refreshStatus, STATUS_MS);
setInterval(tickCountdowns, 1000);
