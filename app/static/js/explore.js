/* 旅遊資訊瀏覽：查詢、篩選、清單，和地圖連動 */
import { $, $$, debounce, drawCount, drawPanel, esc, fitSearch, matcher, norm } from './ui.js';
import { S, atlas, fitSpots } from './main.js';
import * as detail from './detail.js';
import { bindPlaceFilter, checkPlace, checkTags, clearPlace, countTags, drawPlaceFilter, inPlace, noPlace, placeFilter, tagChips, tagLabel } from './options.js';
import { ALL, BAR, multi } from './multi.js';

const TM = window.TravelMap;
const f = { q: '', ...noPlace(), tags: new Set(), level: '', lack: false };      // lack：只看缺少國家、地區或縣市的
let pick = null;            // 勾選
let shown = [];

export const hay = (s) => (s._hay ??= norm([s.name, s.name_local, s.country, s.region, s.prefecture, s.note, s.memo, s.geo_note, s.tags.join(' '), ...s.sources.filter((x) => x.title.includes(' 懶人包：')).map((x) => x.title.split('懶人包：')[1])].join(' ')));

export function glyph(s, cls = '') {
  const [g, c] = TM.typeOf(s.type), l = s.geo_level === '概略' ? 'rough' : s.lat == null ? 'none' : '';
  return `<span class="glyph ${l} ${cls}" style="${TM.paint(c)}" title="${esc(s.type)}">${esc(g)}</span>`;
}
export const place = (s) => [s.region, s.prefecture !== s.region ? s.prefecture : '', (s.country !== '日本' || !s.region) && s.country !== s.prefecture ? s.country : ''].filter(Boolean).join('・');

function filter(skip) {
  const ok = matcher(f.q);
  return S.spots.filter((s) => (skip === 'tags' || !f.tags.size || s.tags.some((t) => f.tags.has(t))) && (!f.lack || !s.prefecture) && inPlace(s, f, skip) && (!f.level || s.geo_level === f.level) && ok(hay(s)));
}
const count = (list, key) => list.reduce((m, s) => m.set(key(s), (m.get(key(s)) || 0) + 1), new Map());

const clearAll = () => { Object.assign(f, { q: '', level: '', lack: false }); clearPlace(f); f.tags.clear(); };
/* id：從異動紀錄點過來時，直接打開這一筆 */
export function show(id) {
  if (S.byId.has(+id)) clearAll();
  drawPanel({
    title: '旅遊資訊瀏覽', top: '<h1 class="sr">旅遊資訊瀏覽</h1>',
    fields: `${fitSearch('搜尋名稱、說明、標籤…', '搜尋旅遊資訊', f.q)}
      ${placeFilter('x')}<select id="level" aria-label="定位精度"></select><i class="brk"></i>
      <div class="chips" id="chips" role="group" aria-label="標籤"></div>`,
    lead: ALL, tools: '<button class="btn small main" id="add">＋ 新增</button>',
    before: '<p class="lack" id="lack" hidden></p>', after: BAR,
  });
  pick = multi({ root: '#panel', label: '加入專案', get: (id) => S.byId.has(+id), shown: () => shown, go: (b, ids, done) => detail.addMenu(b, ids.map(Number), 'spots', done) });
  $('#q').addEventListener('input', debounce((e) => { f.q = e.target.value; render(true); }));
  bindPlaceFilter('x', f, () => render(true));
  $('#level').addEventListener('change', (e) => { f.level = e.target.value; render(true); });
  $('#chips').addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; const t = b.dataset.tag; f.tags.has(t) ? f.tags.delete(t) : f.tags.add(t); render(true); });
  $('#lack').addEventListener('click', (e) => { if (e.target.closest('button')) { f.lack = !f.lack; render(true); } });
  $('#reset').addEventListener('click', () => { clearAll(); $('#q').value = ''; render(true); });
  $('#add').addEventListener('click', () => detail.edit(null));
  $('#list').addEventListener('click', (e) => {
    if (pick.click(e)) return;
    const li = e.target.closest('li[data-id]'); if (li) detail.open(+li.dataset.id);
  });
  render(true);
  if (S.byId.has(+id)) detail.open(+id);
}

export function refresh() { render(); }

function render(fit = false) {
  checkPlace(f); checkTags('spots', f.tags);
  const lack = S.spots.filter((s) => !s.prefecture).length;       // 還原舊備份或帶入彙整 HTML 之後才會有
  if (!lack) f.lack = false;
  $('#lack').hidden = !lack;
  $('#lack').innerHTML = lack ? `有 ${lack} 筆缺少國家、地區或縣市，請編輯補上。<button type="button" class="link">${f.lack ? '顯示全部' : '只看這些'}</button>` : '';
  shown = filter();
  drawPlaceFilter('x', f, filter);
  const byLevel = count(shown, (s) => s.geo_level);
  $('#level').innerHTML = '<option value="">全部定位精度</option>' + S.levels.filter((k) => byLevel.has(k) || k === f.level).map((k) => `<option${k === f.level ? ' selected' : ''} value="${k}">${k}（${byLevel.get(k) || 0}）</option>`).join('');
  $('#chips').innerHTML = tagChips('spots', f.tags, countTags(filter('tags')));
  const missing = shown.filter((s) => s.lat == null).length;
  const active = !!(f.q || f.country || f.tags.size || f.level || f.lack);
  drawCount(`${shown.length} 筆${missing ? `，${missing} 筆未定位` : ''}`, active);
  $('#list').innerHTML = shown.length ? shown.map((s) => `<li class="item${s.id === detail.current() ? ' on' : ''}${pick.cls(s)}" data-id="${s.id}">
      ${pick.check(s)}${glyph(s)}
      <div class="grow"><h3><button type="button">${esc(s.name)}</button></h3><p class="meta">${esc(place(s))} ${s.lat == null ? '<span class="tag">未定位</span>' : ''} ${s.tags.filter((t) => t !== s.type).map((t) => tagLabel('spots', t)).join(' ')} ${s.projects.map((p) => `<span class="tag proj">${esc(p.name)}</span>`).join(' ')}</p>
      <p class="txt">${esc(s.note)}</p></div></li>`).join('')
    : !S.spots.length ? '<li class="empty"><p>還沒有任何旅遊資訊。按上方的「＋ 新增」加入第一筆，或到「設定」下載範本，用 Excel 填好再一次匯入。</p><a class="btn main" href="#settings">前往設定</a></li>'
    : `<li class="empty"><p>沒有符合條件的旅遊資訊。</p><button class="btn" onclick="document.getElementById('reset').click()">清除篩選</button></li>`;
  pick.draw();
  atlas.spots.set(shown);
  if (fit) fitSpots(active ? shown : []);
}

/* 內容面板開關時，同步清單上的選取狀態 */
export function mark(id) {
  $$('#list .item.on').forEach((e) => e.classList.remove('on'));
  const li = id && $(`#list [data-id="${id}"]`);
  if (li) { li.classList.add('on'); li.scrollIntoView({ block: 'nearest' }); }
}
