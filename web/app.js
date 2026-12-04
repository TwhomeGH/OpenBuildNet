import { get } from './js/api.js';
import { $, el, tickCountdowns } from './js/dom.js';
import { clock, timezoneLabel } from './js/format.js';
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
    renderNodes(status);
    renderOverview(status, state.tasks);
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
    renderStats(data.tasks);
    $('#scope').textContent =
      `範圍：${data.roots.join('；')}。僅含本機已保存紀錄，未下載的遠端歷史不在此列。略過 ${data.invalid_records} 筆無效紀錄。`;
    renderList();
    renderNodes(status);
    renderOverview(status, data.tasks);
    if (!state.selected && data.tasks.length)
      await selectTask(data.tasks.find((t) => t.files.video)?.id || data.tasks[0].id);
  } catch (error) {
    $('#notice').textContent = `${error.message}。畫面保留上次資料，不能視為最新狀態。`;
  } finally {
    state.busy = false;
    $('#refresh').disabled = false;
  }
}

function bindNavigation() {
  const headings = { tasks: '任務與成果', overview: '全局總覽', nodes: '設備監控' };
  for (const button of document.querySelectorAll('[data-view]'))
    button.addEventListener('click', () => {
      const view = button.dataset.view;
      for (const other of document.querySelectorAll('[data-view]'))
        other.classList.toggle('active', other === button);
      $('#tasks-view').hidden = view !== 'tasks';
      $('#overview-view').hidden = view !== 'overview';
      $('#nodes-view').hidden = view !== 'nodes';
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
