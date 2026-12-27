/* 旅遊規劃：專案清單（整頁的卡片，沒有圖台），以及單一專案的行程（圖台） */
import { $, $$, SEARCH_ICON, api, attempt, bindHead, confirmBox, dateRange, dayDate, debounce, drawCount, drawPanel, esc, fitSearch, matcher, norm, toKey, toast, tripDays } from './ui.js';
import { S, atlas, fitSpots, refresh as reloadAll, setView, tipOf } from './main.js';
import { glyph, hay, place } from './explore.js';
import * as detail from './detail.js';
import * as tips from './tips.js';
import * as proposals from './proposals.js';
import { projectLog } from './log.js';
import { bindMulti, countTags, drawMulti, memberTag, multiSelect, tagChip } from './options.js';
import { ALL, BAR, multi } from './multi.js';

const TM = window.TravelMap;
const own = (x) => x.kind === 'proposals', who = (x) => (own(x) ? `<span class="tag got">提案</span> ${x.members.map(memberTag).join(' ')}` : '');      // 直接放進專案的旅遊成員提案
const itags = new Set(), idays = new Set();        // 專案內的查詢條件：標籤、天數（'1'、'2'…，'0' 是未排日期），都可以複選
let q = '', iq = '', routes = null, dragId = null, tipsOpen = true, pick = null, shown = [];      // pick、shown：專案內的勾選、目前的清單。勾選的 ID 是代號；旅遊tips 前面多一個 t（例：t19），才不會和行程的混在一起

let kept = null;            // 離開「旅遊規劃」時記下的操作，回到同一個專案（或專案清單）時接著做
export function show() {
  const back = kept?.id === S.projectId ? kept : null, p = S.projects.find((x) => x.id === S.projectId);
  kept = null;
  if (!back) clearFilter();
  if (S.projectId && !p) { location.hash = '#plan'; return; }
  p ? openProject(p, back?.picked) : listProjects();
  draw(!back);
  if (back) p ? resume(p, back) : $('#page').scrollTop = back.scroll;
}
/* 切換到其他主選單前呼叫。查詢條件（iq、itags、idays、q）和旅遊tips 有沒有展開本來就會留著，這裡記下其他的 */
export function leave() {
  kept = !S.projectId ? { id: null, scroll: $('#page').scrollTop } : {
    id: S.projectId, picked: pick.ids(), open: detail.current(), asking: $('#panel').classList.contains('asking'), view: [atlas.map.getCenter(), atlas.map.getZoom()],
    scroll: [['#list', $('#list').scrollTop], ['#ptips ul', $('#ptips ul')?.scrollTop], ['#detail .dbody', $('#detail .dbody')?.scrollTop]],
  };
}
function resume(p, back) {
  $('#panel').classList.toggle('asking', back.asking);
  if (p.items.some((i) => i.key === back.open)) detail.open(back.open, { fly: false });
  setView(...back.view);
  for (const [sel, top] of back.scroll) if (top && $(sel)) $(sel).scrollTop = top;
}
function clearFilter() { iq = ''; itags.clear(); idays.clear(); }
export function refresh() {
  if (S.projectId && !S.projects.some((p) => p.id === S.projectId)) { location.hash = '#plan'; return; }
  if (S.projectId) head(S.projects.find((p) => p.id === S.projectId));
  draw();
}
const draw = (fit) => (S.projectId ? drawItems(S.projects.find((p) => p.id === S.projectId), fit) : drawProjects());

/* ---------- 專案清單 ---------- */
function listProjects() {
  $('#page').innerHTML = `<div class="tippage"><div class="row between"><h1>旅遊規劃</h1><button class="btn main" id="p-add">＋ 新增專案</button></div>
    <div class="qhead" role="search" aria-label="查詢條件"><div class="tipbar"><div class="search grow">${SEARCH_ICON}<input type="search" id="p-q" placeholder="搜尋專案名稱、說明、景點、tips…" aria-label="搜尋旅遊規劃專案" value="${esc(q)}"></div></div>
    <div class="row tipcount"><b id="p-n" aria-live="polite"></b><button class="link" id="p-reset">清除篩選</button></div></div>
    <div class="tips" id="p-list"></div></div>`;
  const changed = bindHead(drawProjects);
  $('#p-add').addEventListener('click', add);
  $('#p-q').addEventListener('input', debounce((e) => { q = e.target.value; changed(); }));
  $('#p-reset').addEventListener('click', () => { q = $('#p-q').value = ''; changed(); });
  $('#p-list').addEventListener('click', (e) => {
    if (e.target.closest('[data-new]')) return add();
    const card = e.target.closest('[data-id]'); if (!card) return;
    act[e.target.closest('[data-a]')?.dataset.a || 'open'](S.projects.find((p) => p.id === +card.dataset.id));
  });
}
async function add() {
  const r = await detail.projectForm(null);
  if (!r) return;
  await attempt(reloadAll); location.hash = '#plan/' + r.value;
}
const act = {
  log: (p) => projectLog(p),
  open: (p) => { location.hash = '#plan/' + p.id; },
  async edit(p) { if (await detail.projectForm(p)) { await attempt(reloadAll); toast('已儲存'); } },
  async delete(p) {
    if (!await confirmBox('刪除旅遊規劃專案', `<p>要刪除「${esc(p.name)}」和它的行程安排（${p.items.length} 筆景點）嗎？刪除後無法在畫面上復原。</p><p class="hint">「旅遊資訊瀏覽」「旅遊tips」和「旅遊成員提案」裡的資料會保留。</p>`, '刪除專案')) return;
    await attempt(async () => { await api('DELETE', `projects/${p.id}`); await reloadAll(); toast('已刪除專案'); });
  },
  async export(p) {
    if (!p.items.length && !p.tips.length) return toast('這個專案還沒有景點或旅遊tips，請先加入再匯出', true);
    const a = document.createElement('a'); a.href = `/api/projects/${p.id}/export`; a.download = ''; document.body.append(a); a.click(); a.remove();
    toast('已匯出 HTML，傳到手機就能離線查看');
  },
};
function drawProjects() {
  const ok = matcher(q), list = S.projects.filter((p) => ok(norm([p.name, p.note, ...p.items.map((i) => S.byKey.get(i.key)?.name), ...p.tips.map((k) => tipOf(k)?.title ?? tipOf(k)?.name)].join(' '))));
  $('#p-n').textContent = `${list.length} 個專案`;
  $('#p-reset').hidden = !q;
  $('#p-list').innerHTML = list.map((p) => `<article class="tip" data-id="${p.id}"><p class="meta">${esc(dateRange(p))}</p>
      <h3><button type="button" data-a="open">${esc(p.name)}</button></h3>
      <p class="txt">${esc(p.note)}</p>
      <p class="meta">${p.items.length} 筆景點${p.tips.length ? `・${p.tips.length} 則tips` : ''}</p>
      <p class="meta">${p.created_by ? `建立者 ${esc(p.created_by)}・` : ''}最後更新 ${esc(p.updated_at.slice(0, 16).replaceAll('-', '/'))}${p.updated_by ? `（${esc(p.updated_by)}）` : ''}</p>
      <div class="row"><button class="btn small" data-a="open">開啟</button><button class="btn small" data-a="edit">編輯</button><button class="btn small" data-a="export">匯出 HTML</button><button class="btn small danger" data-a="delete">刪除</button></div></article>`).join('')
    || (S.projects.length ? '<div class="empty"><p>沒有符合的專案。</p></div>'
      : '<div class="empty"><p>還沒有旅遊規劃專案。先建立一個專案，再從「旅遊資訊瀏覽」把想去的地方加進來。</p><button class="btn main" data-new>＋ 新增專案</button></div>');
}

/* ---------- 單一專案 ---------- */
/* start：一開始就勾選的項目 */
function openProject(p, start) {
  drawPanel({
    title: p.name, top: '<div class="ptop"><a href="#plan">← 所有專案</a><div id="ph"></div></div>',
    fields: `${fitSearch('搜尋這個專案的旅遊資訊…', '搜尋專案內的旅遊資訊', iq)}
      ${multiSelect('iday', '天數')}<div class="chips" id="itags" role="group" aria-label="標籤"></div>`,
    lead: ALL, tools: '<a href="#explore" title="加入景點">＋ 景點</a><a href="#tips" title="加入旅遊tips">＋ tips</a><a href="#proposals" title="加入旅遊成員提案">＋ 提案</a>', list: '<div id="ptips"></div><ul class="list" id="list"></ul>', after: BAR,
  });
  const project = () => S.projects.find((x) => x.id === p.id), split = (ids) => [ids.filter((x) => x[0] !== 't').map(toKey), ids.filter((x) => x[0] === 't').map((x) => toKey(x.slice(1)))];
  pick = multi({
    root: '#panel', label: '移出專案', danger: true, start, shown: () => shown,
    get: (id) => { const [[k], [t]] = split([id]); return k === undefined ? project()?.tips.includes(t) : project()?.items.some((i) => i.key === k); },
    text: (ids) => { const [items, tips_] = split(ids); return [items.length && `<b>${items.length}</b> 筆景點`, tips_.length && `<b>${tips_.length}</b> 則tips`].filter(Boolean).join('、'); },
    go: async (b, ids, done) => { b.disabled = true; if (await takeOut(project(), ...split(ids))) done(); b.disabled = false; },
  });
  head(p);
  $('#q').addEventListener('input', debounce((e) => { iq = e.target.value; draw(true); }));
  $('#itags').addEventListener('click', (e) => { const t = e.target.closest('button')?.dataset.tag; if (!t) return; itags.has(t) ? itags.delete(t) : itags.add(t); draw(true); });
  bindMulti('iday', idays, () => draw(true));
  $('#reset').addEventListener('click', () => { clearFilter(); $('#q').value = ''; draw(true); });
  $('#ptips').addEventListener('click', (e) => { if (pick.click(e)) return; const k = toKey(e.target.closest('[data-tip]')?.dataset.tip), t = k && tipOf(k); if (t) own(t) ? proposals.view(t.id) : tips.view(t.id); });
  const list = $('#list');
  list.addEventListener('click', (e) => { if (pick.click(e)) return; const li = e.target.closest('li[data-id]'); if (li) detail.open(toKey(li.dataset.id)); });
  list.addEventListener('dragstart', (e) => { const li = e.target.closest('li[data-id]'); if (!li) return; dragId = toKey(li.dataset.id); li.classList.add('drag'); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', li.dataset.id); });
  const clear = () => $$('.drop', list).forEach((x) => x.classList.remove('drop'));
  list.addEventListener('dragover', (e) => { const t = e.target.closest('[data-day]'); if (dragId == null || !t) return; e.preventDefault(); clear(); t.classList.add('drop'); });
  list.addEventListener('dragend', () => { dragId = null; clear(); $$('.drag', list).forEach((x) => x.classList.remove('drag')); });
  list.addEventListener('drop', (e) => {
    const t = e.target.closest('[data-day]'); if (dragId == null || !t) return;
    e.preventDefault(); const id = dragId; dragId = null; clear();
    move(S.projects.find((x) => x.id === S.projectId), id, +t.dataset.day || null, t.dataset.id ? toKey(t.dataset.id) : null, t.classList.contains('day') ? 'first' : 'last');
  });
}
function head(p) {
  $('#rtitle').textContent = p.name;
  $('#ph').innerHTML = `<h1>${esc(p.name)}</h1><span>${esc(dateRange(p))}</span><span class="grow note" title="${esc(p.note)}">${esc(p.note)}</span>
    <button class="btn small main" data-a="export">匯出 HTML</button><button class="btn small" data-a="log">異動紀錄</button><button class="btn small" data-a="edit">編輯專案</button><button class="btn small danger" data-a="delete">刪除專案</button>`;
  $$('[data-a]', $('#ph')).forEach((b) => b.addEventListener('click', () => act[b.dataset.a](S.projects.find((x) => x.id === p.id))));
}
const filtering = () => !!(iq || itags.size || idays.size);

/* 移出專案：一筆或多筆共用。不必再確認，移錯了可以按「復原」，天數、順序和行程備註都會回來。items：行程裡的代號；tips_：旅遊tips 裡的代號 */
export async function takeOut(p, items, tips_ = []) {
  const n = items.length + tips_.length, one = n === 1 && (items.length ? S.byKey.get(items[0]) : tipOf(tips_[0])), isTip = (k) => typeof k === 'number';
  let undo = null;
  const ok = await attempt(async () => {
    ({ undo } = await api('POST', `projects/${p.id}/remove`, { items: [...items, ...tips_.filter((k) => !isTip(k))], tips: tips_.filter(isTip) }));
    if (items.includes(detail.current())) detail.close();
    await reloadAll();
  });
  if (ok) toast(`已把${one ? `「${one.name ?? one.title}」` : ` ${n} 筆`}移出「${p.name}」`, false, () => attempt(async () => { await api('POST', `projects/${p.id}/restore`, { undo }); await reloadAll(); toast('已復原'); }));
  return ok;
}

/* 專案的旅遊tips：適用整趟旅程，所以放在每天的行程上面 */
function drawTips(p) {
  const ok = matcher(iq), list = p.tips.map(tipOf).filter((t) => t && ok(own(t) ? proposals.hay(t) : tips.hay(t))), el = $('#ptips');
  el.innerHTML = list.length ? `<details class="ptips"${tipsOpen || iq ? ' open' : ''}><summary>旅遊tips（${list.length}）</summary><ul>${list.map((t) => `<li class="${pick.cls({ id: 't' + t.key })}" data-pick="t${t.key}">${pick.check({ id: 't' + t.key, name: t.title ?? t.name })}<button type="button" data-tip="${t.key}">${own(t) ? proposals.glyph(t) : tips.glyph(t)}<span>${esc(t.title ?? t.name)} ${who(t)}</span></button></li>`).join('')}</ul></details>` : '';
  $('details', el)?.addEventListener('toggle', (e) => { if (!iq) tipsOpen = e.target.open; });
  return list.map((t) => ({ id: 't' + t.key }));
}

function drawItems(p, fit) {
  const tipList = drawTips(p);
  const total = Math.max(tripDays(p), ...p.items.map((i) => i.day || 0), 0);
  const rows = p.items.map((i) => ({ i, s: S.byKey.get(i.key) })), at = new Map();
  for (const r of rows) { const n = (at.get(r.i.day) || 0) + 1; at.set(r.i.day, n); r.n = n; }
  // 清掉已經不能選的條件：專案裡不再用到的標籤，或專案縮短後多出來的天數
  const used = countTags(rows.map((r) => r.s)), slots = [...Array.from({ length: total }, (_, k) => k + 1), 0];
  for (const t of itags) if (!used.has(t)) itags.delete(t);
  for (const d of idays) if (!slots.includes(+d)) idays.delete(d);
  const ok = matcher(iq), match = (skip) => rows.filter((r) => (skip === 'tags' || !itags.size || r.s.tags.some((t) => itags.has(t)))
    && (skip === 'days' || !idays.size || idays.has(String(r.i.day || 0))) && ok((own(r.s) ? proposals.hay(r.s) : hay(r.s)) + ' ' + norm(r.i.memo))), list = match();
  const byTag = countTags(match('tags').map((r) => r.s)), byDay = match('days').reduce((m, r) => m.set(r.i.day || 0, (m.get(r.i.day || 0) || 0) + 1), new Map());
  $('#itags').innerHTML = S.tags.spots.filter((t) => used.has(t.name)).map((t) => tagChip('spots', t.name, itags.has(t.name), byTag.get(t.name) || 0)).join('');
  drawMulti('iday', { label: '天數', picked: idays, list: slots.map((d) => ({ k: String(d), name: d ? `第 ${d} 天` : '未排日期', note: d ? dayDate(p.start_date, d) : '', n: byDay.get(d) || 0 })) });
  drawCount(filtering() ? `${list.length}／${rows.length} 筆` : `${rows.length} 筆景點`, filtering());
  const days = [...Array.from({ length: total }, (_, k) => k + 1), null], drag = !filtering();
  shown = [...tipList, ...days.flatMap((d) => list.filter((r) => r.i.day === d)).map((r) => ({ id: r.i.key }))];
  $('#list').innerHTML = !rows.length ? `<li class="empty"><p>這個專案還沒有景點。到「旅遊資訊瀏覽」點選景點，按「加入專案」；也可以從「旅遊成員提案」直接加入。</p><a class="btn main" href="#explore">前往旅遊資訊瀏覽</a></li>`
    : days.map((d) => {
      const here = list.filter((r) => r.i.day === d);
      if (!here.length && (filtering() || (d === null && total))) return '';
      const path = here.filter((r) => r.s.lat != null), len = path.slice(1).reduce((a, r, k) => a + TM.distance([path[k].s.lat, path[k].s.lng], [r.s.lat, r.s.lng]), 0);
      return `<li class="day" data-day="${d || 0}" style="--c:${TM.dayColor(d)}"><b>${d ? `第 ${d} 天` : '未排日期'}</b><span>${dayDate(p.start_date, d)}</span>${d && path.length > 1 && !filtering() ? `<span class="dist">直線共 ${TM.km(len)}</span>` : ''}</li>`
        + (here.map((r) => `<li class="item${r.i.key === detail.current() ? ' on' : ''}${pick.cls({ id: r.i.key })}" data-id="${r.i.key}" data-day="${d || 0}" draggable="${drag}">${pick.check({ id: r.i.key, name: r.s.name })}${d ? `<span class="num" style="--c:${TM.dayColor(d)}">${r.n}</span>` : own(r.s) ? proposals.glyph(r.s) : glyph(r.s)}
          <div class="grow"><h3><button type="button">${esc(r.s.name)}</button></h3><p class="meta">${esc([r.s.type, place(r.s)].filter(Boolean).join('・'))} ${r.s.lat == null ? '<span class="tag">未定位</span>' : ''} ${who(r.s)}</p>${r.i.memo ? `<p class="txt" style="color:var(--ink)">${esc(r.i.memo)}</p>` : `<p class="txt">${esc(r.s.note)}</p>`}</div></li>`).join('') || `<li class="dayempty" data-day="${d || 0}">把景點拖曳到這一天</li>`);
    }).join('') || '<li class="empty"><p>沒有符合條件的旅遊資訊。</p></li>';
  pick.draw();
  // 地圖：排了日期的用「當天第幾站」編號與當天顏色，並連成路線
  clearRoutes();
  routes = L.layerGroup().addTo(atlas.map);
  for (const d of days) {
    const path = list.filter((r) => d && r.i.day === d && r.s.lat != null).map((r) => [r.s.lat, r.s.lng]);
    if (path.length > 1) { L.polyline(path, { color: '#0B1218', weight: 7, opacity: .8, interactive: false }).addTo(routes); L.polyline(path, { color: TM.onMap(TM.dayColor(d)), weight: 3.5, dashArray: '1 7', lineCap: 'round', interactive: false }).addTo(routes); }
  }
  atlas.spots.set(list.map((r) => ({ ...r.s, id: r.i.key, ...(r.i.day ? { badge: r.n, color: TM.dayColor(r.i.day) } : {}) })), { radius: 16 });
  if (fit) fitSpots(list.map((r) => r.s));
}
export function clearRoutes() { routes?.remove(); routes = null; }

/* 把 id（代號）移到某一天的 before 之前（沒有 before 就放到當天最前或最後） */
async function move(p, id, day, before, where) {
  if (id === before) return;
  const rest = p.items.filter((i) => i.key !== id).map((i) => ({ key: i.key, day: i.day })), me = { key: id, day };
  let at = before != null ? rest.findIndex((i) => i.key === before) : where === 'first' ? rest.findIndex((i) => i.day === day) : -1;
  if (at < 0) { at = rest.length; for (let k = rest.length - 1; k >= 0; k--) if (rest[k].day === day) { at = k + 1; break; } }
  rest.splice(at, 0, me);
  await reorder(p, rest);
}
/* 送出新的順序，並附上畫面上原本的順序；剛被 AI 或其他視窗改過時不覆蓋，改成重新載入 */
export const dragging = () => dragId != null;
const reorder = (p, order) => attempt(async () => {
  const r = await api('PUT', `projects/${p.id}/order`, { order, was: p.items.map((i) => ({ key: i.key, day: i.day })) });
  await reloadAll();
  if (r.stale) toast('行程剛被改過，已更新成最新內容，請再操作一次', true);
});
/* 當天順序往前或往後一格 */
export function shift(p, id, step) {
  const me = p.items.find((i) => i.key === id), day = p.items.filter((i) => i.day === me.day), k = day.indexOf(me), other = day[k + step];
  if (!other) return toast(step < 0 ? '已經是當天第一站' : '已經是當天最後一站');
  const order = p.items.map((i) => ({ key: i.key, day: i.day })), a = p.items.indexOf(me), b = p.items.indexOf(other);
  [order[a], order[b]] = [order[b], order[a]];
  return reorder(p, order);
}
export function mark(id) {
  $$('#list .item.on').forEach((e) => e.classList.remove('on'));
  const li = id && $(`#list li[data-id="${id}"]`);
  if (li) { li.classList.add('on'); li.scrollIntoView({ block: 'nearest' }); }
}
