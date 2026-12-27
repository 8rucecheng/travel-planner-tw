/* 異動紀錄：誰在什麼時候改了什麼。「設定」的頁籤看全部，專案裡的按鈕只看該專案 */
import { $, SEARCH_ICON, api, attempt, debounce, esc, openDialog } from './ui.js';
import { S } from './main.js';
import * as detail from './detail.js';
import * as tips from './tips.js';

const WEEK = '日一二三四五六';
const dayTitle = (d) => `${d.replaceAll('-', '/')}（${WEEK[new Date(d + 'T00:00:00').getDay()]}）`;
const LOOK = { 新增: 'plus', 加入專案: 'plus', 新增至旅遊資訊瀏覽: 'plus', 新增至旅遊tips: 'plus', 刪除: 'minus', 移出專案: 'minus' };

/* 名稱：資料還在就做成連結 */
function link(kind, x) {
  const name = esc(x.name);
  if (kind === 'spots' && S.byId.has(x.item)) return `<a href="#explore/${x.item}">${name}</a>`;
  if (kind === 'tips' && S.tipById.has(x.item)) return `<button type="button" class="link" data-tip="${x.item}">${name}</button>`;
  if (kind === 'proposals' && S.proposalById.has(x.item)) return `<a href="#proposals/${x.item}">${name}</a>`;
  if (kind === 'project' && S.projects.some((p) => p.id === x.item)) return `<a href="#plan/${x.item}">${name}</a>`;
  return `<span>${name}</span>`;
}

/* 在 el 裡畫出查詢條件與清單，回傳 { refresh }。project：只看這個專案 */
export function logView(el, project = null) {
  const f = { q: '', by: '', kind: '', action: '', from: '', to: '' };
  let groups = [], turn = 0, kinds = {};
  el.innerHTML = `<div class="logview"><div class="tipbar"><div class="search">${SEARCH_ICON}<input type="search" data-f="q" placeholder="搜尋名稱、修改內容…" aria-label="搜尋異動紀錄"></div>
      <select data-f="by" aria-label="使用者"></select>${project ? '' : '<select data-f="kind" aria-label="類型"></select>'}<select data-f="action" aria-label="動作"></select>
      <label class="range">日期<input type="date" data-f="from" aria-label="開始日期">～<input type="date" data-f="to" aria-label="結束日期"></label></div>
    <div class="row tipcount"><b data-n aria-live="polite"></b><button type="button" class="link" data-reset hidden>清除篩選</button><button type="button" class="link" data-new hidden>有新的異動，重新整理</button></div>
    <div data-list></div><button type="button" class="btn" data-more hidden>載入更多</button></div>`;
  const list = $('[data-list]', el), input = (k) => $(`[data-f=${k}]`, el);
  const url = (offset) => 'log?' + new URLSearchParams({ ...f, offset, ...(project ? { project } : {}) });
  const choose = (k, all, names) => { input(k).innerHTML = `<option value="">${all}</option>` + names.map(([v, t]) => `<option value="${esc(v)}"${v === f[k] ? ' selected' : ''}>${esc(t)}</option>`).join(''); };

  /* 一行摘要：加入、移出列出是哪些，其他列出改了哪些欄位 */
  function brief(g) {
    const moved = g.action === '加入專案' || g.action === '移出專案';
    if (!moved && (g.action === '新增' || g.action === '刪除')) return '';
    const all = moved ? Object.values(g.detail).flatMap(([a, b]) => b || a) : Object.entries(g.detail).map(([k, [a]]) => (a === null && !detail.FIELD[k] ? `${k} ${detail.plain(g.detail[k][1])}` : detail.FIELD[k] || k));
    return all.slice(0, 4).join('、') + (all.length > 4 ? ` 等 ${all.length} 項` : '');
  }
  function row(g, i) {
    const from = g.since.slice(11, 16), to = g.at.slice(11, 16);
    const time = `<time>${from === to ? to : `${from}～${to}`}</time><b class="who">${esc(g.by)}</b><span class="tag act ${LOOK[g.action] || ''}">${esc(g.action)}</span>`, kind = project ? '' : `<small>${esc(kinds[g.kind])}</small>`;
    if (!g.detail) return `<details class="logrow" data-group="${i}"><summary>${time}<span class="grow">${kind} <b>${g.rows.length} 筆</b></span></summary><div class="logbody"></div></details>`;
    const what = brief(g), text = `${time}<span class="grow">${project ? esc(what || g.rows[0].name) : `${kind} ${link(g.kind, g.rows[0])}${what ? `<small>　${esc(what)}</small>` : ''}`}</span>`;
    return Object.keys(g.detail).length ? `<details class="logrow"><summary>${text}</summary><div class="logbody">${detail.changed(g.detail)}</div></details>` : `<div class="logrow">${text}</div>`;
  }
  function draw() {
    let day = '';
    list.innerHTML = groups.map((g, i) => { const d = g.at.slice(0, 10), head = d === day ? '' : `<h3 class="logday">${dayTitle(day = d)}</h3>`; return head + row(g, i); }).join('')
      || `<div class="empty"><p>${Object.values(f).some(Boolean) ? '沒有符合條件的異動紀錄。' : '還沒有異動紀錄。'}</p></div>`;
  }
  async function load(more = false) {
    const mine = ++turn;
    await attempt(async () => {
      const r = await api('GET', url(more ? groups.length : 0));
      if (mine !== turn || !el.isConnected) return;            // 已經有更新的查詢，或已離開這一頁
      groups = more ? [...groups, ...r.groups] : r.groups; kinds = r.kinds;
      choose('by', '全部使用者', r.users.map((x) => [x, x])); choose('action', '全部動作', r.actions.map((x) => [x, x]));
      if (!project) choose('kind', '全部類型', Object.entries(r.kinds));
      $('[data-n]', el).textContent = `${r.total.toLocaleString()} 筆異動`;
      $('[data-reset]', el).hidden = !Object.values(f).some(Boolean);
      $('[data-new]', el).hidden = true; $('[data-more]', el).hidden = !r.more;
      draw();
    });
  }
  const typed = debounce(() => load(), 220);
  el.addEventListener('input', (e) => { const k = e.target.dataset.f; if (k === 'q') { f.q = e.target.value; typed(); } });
  el.addEventListener('change', (e) => { const k = e.target.dataset.f; if (k && k !== 'q') { f[k] = e.target.value; load(); } });
  el.addEventListener('click', (e) => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.tip) { e.preventDefault(); return tips.view(+b.dataset.tip); }
    if ('more' in b.dataset) return load(true);
    if ('new' in b.dataset) return load();
    if ('reset' in b.dataset) { for (const k of Object.keys(f)) { f[k] = ''; input(k) && (input(k).value = ''); } load(); }
  });
  el.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.matches('input')) e.preventDefault(); });      // 在視窗裡按 Enter 不要關掉視窗
  // 展開時才畫內容：一組可能有好幾百筆，每一筆的明細再各自讀取
  el.addEventListener('toggle', (e) => {
    const d = e.target, box = $('.logbody', d);
    if (!d.open || !box || box.innerHTML) return;
    if (d.dataset.group) {
      const g = groups[+d.dataset.group];
      box.innerHTML = g.rows.map((x) => (g.action === '新增' ? `<div class="logrow">${link(g.kind, x)}</div>` : `<details class="logrow" data-key="${x.key}"><summary>${link(g.kind, x)}</summary><div class="logbody"></div></details>`)).join('');
    } else if (d.dataset.key) attempt(async () => { box.innerHTML = detail.changed((await api('GET', `log/${d.dataset.key}`)).detail) || '<p class="hint">沒有記下內容</p>'; });
  }, true);
  load();
  /* 有人更新資料時：正在看展開的內容就先不重畫，改成提示 */
  return { refresh() { if ($('details[open]', el) || groups.length > 60) $('[data-new]', el).hidden = false; else load(); } };
}

/* 專案的異動紀錄 */
export function projectLog(p) {
  return openDialog({
    title: `異動紀錄：${p.name}`, wide: true, cancel: '', submit: '關閉', body: '<div data-log></div><p class="hint" style="margin-top:12px">這裡列出專案的日期、景點與行程的異動。旅遊資訊與 tips 本身的修改，請看「設定 → 異動紀錄」。</p>',
    onOpen(form, d) { logView($('[data-log]', d), p.id); },
  });
}
