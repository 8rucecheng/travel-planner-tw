/* 進入點：載入資料、建立地圖、切換主選單、和伺服器同步 */
import { $, $$, api, attempt, confirmBox, esc, toast } from './ui.js';
import * as explore from './explore.js';
import * as plan from './plan.js';
import * as tips from './tips.js';
import * as proposals from './proposals.js';
import * as settings from './settings.js';
import * as detail from './detail.js';

const TM = window.TravelMap;
export const S = { spots: [], byId: new Map(), tips: [], tipById: new Map(), proposals: [], proposalById: new Map(), byKey: new Map(), projects: [], levels: [], places: [], tags: { spots: [], tips: [], members: [] }, me: { name: '' }, revision: -1, view: '', projectId: null };
export let atlas;           // 圖台（mapcore 建立的物件）
const views = { explore, tips, proposals, plan, settings };

const VERSION = 12;          // 要和 server.py 的 APP_VERSION 相同
export async function reload() {
  const d = await api('GET', 'data');
  if (d.version !== VERSION) throw new Error('工具已經更新，要重新啟動才能使用。請按右上角的「關閉」，再執行一次「啟動旅遊規劃工具.bat」。');      // 網頁是新的，執行中的程式還是舊的
  Object.assign(S, d);
  S.byId = new Map(S.spots.map((s) => [s.id, s]));
  S.tipById = new Map(S.tips.map((t) => [t.id, t]));
  S.proposalById = new Map(S.proposals.map((p) => [p.id, p]));
  // key：專案裡的代號，提案是 p 加 ID（例：p5），其他是 ID。kind：是哪一種資料，也是 API 的路徑
  for (const k of ['spots', 'tips', 'proposals']) for (const x of S[k]) { x.kind = k; x.key = k === 'proposals' ? 'p' + x.id : x.id; x.projects = []; }
  S.byKey = new Map([...S.spots, ...S.proposals].map((x) => [x.key, x]));      // 行程與地圖用
  for (const p of S.projects) for (const x of [...p.items.map((i) => S.byKey.get(i.key)), ...p.tips.map(tipOf)]) x?.projects.push(p);
  for (const k of ['spots', 'tips', 'proposals', 'projects']) for (const x of S[k]) x.created_by = d.creators[k][x.id] || '';
  for (const p of S.projects) p.updated_by = d.editors[p.id] || '';
  // 標籤的圖示與顏色：look 是原本的預設標籤，所以改過名稱的標籤仍沿用原本的圖示。color 是使用者選的顏色，沒有選就用預設的 base
  LOOKS ||= { spots: { ...TM.TYPE }, tips: { ...tips.LOOK } };
  for (const [kind, look, paint] of [['spots', TM.TYPE, TM.PAINT], ['tips', tips.LOOK, tips.PAINT]]) {
    fixed[kind] = new Set(S.tags[kind].filter((t) => t.fixed).map((t) => t.name));
    for (const o of [look, paint]) for (const k of Object.keys(o)) delete o[k];
    for (const t of S.tags[kind]) {
      const [icon, base] = LOOKS[kind][t.look] || ['', t.name.startsWith('NEW') ? '#B4382A' : TM.GREY];      // NEW：帶入新的彙整檔時加上的標籤
      t.base = base;
      if (icon) look[t.name] = [icon, t.color || base]; else paint[t.name] = t.color || base;
    }
    for (const x of S[kind]) x.type = mainTag(kind, x.tags);
  }
  S.tags.members.forEach((t, i) => { t.base = TM.dayColor(i + 1); });      // 旅遊成員預設每個人一種顏色
  // 提案的圖示先看旅遊資訊的標籤，沒有才看旅遊tips 的
  for (const p of S.proposals) p.type = p.tags.length ? mainTag('spots', p.tags) : mainTag('tips', p.tip_tags);
}
/* 專案的旅遊tips 裡，代號是哪一筆：旅遊tips 或提案 */
export const tipOf = (key) => (typeof key === 'string' ? S.byKey : S.tipById).get(key);
const fixed = { spots: new Set(), tips: new Set() };      // 固定標籤的名稱
let LOOKS = null;           // 預設標籤的圖示與顏色
/* 主要標籤：最先出現、有圖示的標籤，決定地圖與卡片的圖示。固定標籤（季節、去過想再次造訪）只有在沒有其他標籤時才拿來當圖示 */
export function mainTag(kind, list) {
  const look = kind === 'spots' ? TM.TYPE : tips.LOOK, own = list.filter((t) => !fixed[kind].has(t)), from = own.length ? own : list;
  return from.find((t) => look[t]) || from[0] || '';
}
/* 修改資料後呼叫：重新載入並更新目前畫面 */
export async function refresh() { await reload(); views[S.view]?.refresh?.(); detail.refresh(); }

/* ---------- 主選單 ---------- */
function route() {
  const [view, id] = (location.hash.slice(1) || 'explore').split('/');
  const next = views[view] ? view : 'explore', was = S.view;
  if (was && was !== next) views[was].leave?.();                    // 離開前先記下操作（旅遊規劃）
  // 離開「旅遊規劃」時，主選單改成連回剛才的專案；已經在裡面時，按主選單回到專案清單
  if (next === 'plan' || was === 'plan') $('.nav a[data-view=plan]').hash = next !== 'plan' && S.projectId ? `#plan/${S.projectId}` : '#plan';
  $$('.nav a').forEach((a) => (a.dataset.view === next ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
  stopMode();                                // 先收掉進行中的地圖操作，它可能暫時換過畫面
  const map = next === 'explore' || (next === 'plan' && !!id);      // 專案清單沒有圖台，開啟專案後才有
  $('#panel').hidden = $('#stage').hidden = !map;
  $('#page').hidden = map; $('#page').scrollTop = 0;
  detail.close();
  atlas.map.closePopup();                    // 上一頁開著的「這個位置有 N 筆」清單
  if (next !== 'plan') plan.clearRoutes();   // 上一頁的行程路線
  S.view = next;
  S.projectId = next === 'plan' && id ? +id : null;
  if (map) atlas.map.invalidateSize({ animate: false });
  views[next].show(id);
}

/* ---------- 地圖工具 ---------- */
const AREAS = [
  ['日本全圖', [[30.8, 128.5], [45.6, 146]]], ['北海道', [[41.3, 139.3], [45.6, 145.9]]], ['東北', [[36.9, 138.9], [41.6, 142.1]]],
  ['關東・東京', [[34.9, 138.7], [37.1, 140.9]]], ['富士山', [[35.05, 138.4], [35.65, 139.1]]], ['中部北陸', [[34.6, 135.9], [38.4, 139.2]]],
  ['關西', [[33.4, 134.2], [35.8, 136.6]]], ['中國・四國', [[32.7, 130.8], [35.7, 134.8]]], ['九州', [[30.9, 128.8], [34.4, 132.1]]],
  ['沖繩本島', [[26.0, 127.2], [27.1, 128.5]]], ['宮古・八重山', [[24.0, 122.9], [25.1, 125.6]]], ['世界', [[-48, -130], [66, 178]]],
];
const LAYERS = [['pref', '都道府縣界'], ['muni', '市區町村（界線與名稱）'], ['rail', '鐵道與車站'], ['hwy', '高速公路'], ['lakes', '湖泊']];
let mode = null;            // 目前的地圖操作：{hint, click, stop}

export function startMode(m) { stopMode(); mode = m; $('#stage').classList.add('picking'); $('#maphint').innerHTML = m.hint; $('#maphint').hidden = false; }
export function stopMode() {
  if (!mode) return;
  const m = mode; mode = null;
  $('#stage').classList.remove('picking'); $('#maphint').hidden = true; m.stop?.();
}

function buildTools() {
  const el = $('#tools'), map = atlas.map;
  el.innerHTML = `<div class="zoom"><button type="button" data-z="1" aria-label="放大">＋</button><button type="button" data-z="-1" aria-label="縮小">－</button></div>
    <select aria-label="移動到地區" id="area"><option value="">移動到…</option>${AREAS.map((a, i) => `<option value="${i}">${a[0]}</option>`).join('')}</select>
    <div style="position:relative"><button type="button" class="btn" id="layerbtn" aria-expanded="false">圖層</button>
      <div class="pop" id="layerpop" hidden>${LAYERS.map(([k, t]) => `<label><input type="checkbox" data-layer="${k}" checked>${t}</label>`).join('')}
      <p style="margin-top:6px;border-top:1px solid var(--line);padding-top:8px">放大地圖會顯示更多車站與地名</p></div></div>
    <button type="button" class="btn" id="measure" aria-pressed="false">測量距離</button>`;
  L.DomEvent.disableClickPropagation(el); L.DomEvent.disableScrollPropagation(el);
  $$('[data-z]', el).forEach((b) => b.addEventListener('click', () => map.setZoom(map.getZoom() + +b.dataset.z)));
  $('#area').addEventListener('change', (e) => { if (e.target.value === '0') fitSpots([]); else if (e.target.value) map.fitBounds(AREAS[e.target.value][1]); e.target.value = ''; });
  $('#layerbtn').addEventListener('click', (e) => { const p = $('#layerpop'); p.hidden = !p.hidden; e.currentTarget.setAttribute('aria-expanded', !p.hidden); });
  document.addEventListener('click', (e) => { if (!e.target.closest('#layerpop,#layerbtn')) { $('#layerpop').hidden = true; $('#layerbtn').setAttribute('aria-expanded', 'false'); } });
  $$('[data-layer]', el).forEach((c) => c.addEventListener('change', () => atlas.toggle(c.dataset.layer, c.checked)));
  $('#measure').addEventListener('click', () => (mode?.name === 'measure' ? stopMode() : measure()));
  map.on('click', (e) => mode?.click?.(e.latlng.wrap()));
  map.on('mousemove', (e) => { const p = e.latlng.wrap(); $('#cursor').textContent = `${p.lat.toFixed(4)}, ${p.lng.toFixed(4)}`; });
  map.on('mouseout', () => { $('#cursor').textContent = ''; });
  L.control.scale({ imperial: false, maxWidth: 130 }).addTo(map);
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && mode) stopMode(); });
}

function measure() {
  const pts = [], line = L.polyline([], { color: TM.onMap('#C2362B', 0.45), weight: 3, dashArray: '6 5', interactive: false }).addTo(atlas.map), marks = L.layerGroup().addTo(atlas.map);
  $('#measure').setAttribute('aria-pressed', 'true');
  let total = 0;
  startMode({
    name: 'measure', hint: '在地圖上依序點選位置，測量直線距離<button type="button" class="btn small" data-stop>結束</button>',
    click(p) {
      if (pts.length) total += TM.distance(pts.at(-1), [p.lat, p.lng]);
      pts.push([p.lat, p.lng]); line.setLatLngs(pts);
      L.circleMarker(p, { radius: 5, color: '#fff', weight: 2, fillColor: TM.onMap('#C2362B', 0.15), fillOpacity: 1, interactive: false }).addTo(marks);
      if (pts.length > 1) $('#maphint').innerHTML = `共 ${esc(TM.km(total))}（直線距離）<button type="button" class="btn small" data-stop>結束</button>`;
    },
    stop() { line.remove(); marks.remove(); $('#measure').setAttribute('aria-pressed', 'false'); },
  });
}

/* 在地圖上點選座標，得到 {lat, lng}；取消得到 null。沒有地圖的頁面（旅遊成員提案）會暫時換成地圖，點完再換回來。at：表單原本填的座標 */
export function pickPoint(at) {
  return new Promise((resolve) => {
    let got = null;
    const page = $('#page'), away = !page.hidden, top = page.scrollTop;
    if (away) {
      page.hidden = true; $('#stage').hidden = false;
      atlas.spots.set([]); fitSpots(at.lat && at.lng ? [at] : [], 9);
    }
    startMode({
      hint: '請在地圖上點選位置<button type="button" class="btn small" data-stop>取消</button>',
      click(p) { got = { lat: +p.lat.toFixed(5), lng: +p.lng.toFixed(5) }; stopMode(); },
      stop() { if (away) { $('#stage').hidden = true; page.hidden = false; page.scrollTop = top; } resolve(got); },
    });
  });
}

/* 把地圖移到某個位置，避開右側的內容面板 */
export function focusOn(lat, lng, zoom) {
  const map = atlas.map, z = Math.max(map.getZoom(), zoom);
  const side = $('#detail').hidden || innerWidth < 761 ? 0 : 390;
  const p = map.project([lat, lng], z).add([side / 2, 0]);
  map.flyTo(map.unproject(p, z), z, { duration: 0.6 });
}
export function fitSpots(spots, maxZoom = 12) {
  const map = atlas.map, b = spots.filter((s) => s.lat != null).map((s) => [s.lat, s.lng]);
  map.invalidateSize({ animate: false });                // 頂部查詢條件的高度變了，地圖大小也會變
  if (map._animatingZoom) return map.once('zoomend', () => fitSpots(spots, maxZoom));      // 縮放動畫中的要求會被 Leaflet 忽略，等它結束
  const side = $('#detail').hidden || map.getSize().x < 700 ? 0 : 340;                           // 避開右側的內容面板
  if (b.length) map.fitBounds(b, { paddingTopLeft: [40, 70], paddingBottomRight: [40 + side, 50], maxZoom });
  else map.setView([38.1, 137.4], innerHeight > 640 ? 6 : 5);
}

/* 直接回到某個中心點與縮放層級，沒有動畫 */
export function setView(center, zoom) {
  const map = atlas.map;
  map.invalidateSize({ animate: false });
  if (map._animatingZoom) return map.once('zoomend', () => setView(center, zoom));      // 理由同 fitSpots
  map.setView(center, zoom, { animate: false });
}

/* ---------- 啟動 ---------- */
async function start() {
  const get = (n) => fetch(`geo/${n}.json`).then((r) => r.json());
  const [world, japan, rail, labels] = await Promise.all([get('world'), get('japan'), get('rail'), get('labels'), reload()]);
  atlas = TM.create($('#map'), { world, japan, rail, labels }, { onPick: (id) => { if (!mode) detail.open(id); } });
  window.atlas = atlas;
  buildTools();
  new ResizeObserver(() => atlas.map.invalidateSize({ animate: false })).observe($('#stage'));
  $('#maphint').addEventListener('click', (e) => { if (e.target.closest('[data-stop]')) stopMode(); });
  addEventListener('hashchange', route);
  route();
  // AI（MCP）或其他視窗改了資料，幾秒內自動更新
  setInterval(async () => {
    if (document.hidden || $('dialog[open]') || plan.dragging()) return;
    try {
      const { revision, last } = await api('GET', 'revision');
      if (revision !== S.revision) { await refresh(); if (last && last.by !== S.me.name) toast(`${last.by} 剛剛更新了資料`); }
    } catch { /* 伺服器關閉時不打擾 */ }
  }, 4000);
}
$('#quit').addEventListener('click', async () => {
  if (!await confirmBox('關閉旅遊規劃工具？', '<p>資料都已儲存。要再使用時，執行「啟動旅遊規劃工具.bat」。</p>', '關閉工具', false)) return;
  if (await attempt(() => api('POST', 'shutdown'))) document.body.innerHTML = '<div class="empty" style="margin:auto"><h1>已關閉</h1><p>可以關掉這個分頁了。</p></div>';
});
start().catch((e) => { $('#panel').innerHTML = `<div class="empty"><p class="err">${esc(e.message)}</p></div>`; });
