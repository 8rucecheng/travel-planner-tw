/* 旅遊tips：沒有具體地點的旅遊資訊，以資訊卡片呈現（「旅遊規劃」的專案也會用到這裡的內容視窗） */
import { $, $$, SEARCH_ICON, api, attempt, bindHead, confirmBox, debounce, esc, matcher, norm, openDialog, saveChanges, toast } from './ui.js';
import { S, refresh as reloadAll } from './main.js';
import * as detail from './detail.js';
import { takeOut } from './plan.js';
import { place } from './explore.js';
import { bindPlaceFields, bindPlaceFilter, bindTags, checkPlace, checkTags, clearPlace, countTags, drawPlaceFilter, inPlace, noPlace, placeFields, placeFilter, readPlace, readTags, tagChips, tagField, tagLabel } from './options.js';
import { ALL, BAR, multi } from './multi.js';

/* 標籤 → [圖示字, 顏色]；自訂的標籤用第一個字 */
export const LOOK = {
  行程攻略: ['攻', '#5B6470'], 交通票券: ['票', '#2565A8'], 住宿訂房: ['宿', '#855628'], 費用預算: ['費', '#2C7A57'], 行李: ['李', '#4A6680'],
  App工具: ['A', '#7450A0'], 美食: ['食', '#A85D00'], 購物: ['購', '#A03F78'], 時機天氣: ['時', '#187C8B'], 注意事項: ['注', '#B4382A'],
};
export const PAINT = {};      // 沒有圖示的標籤各是什麼顏色
export const look = (c) => LOOK[c] || [(c || '記').slice(0, 1), PAINT[c] || window.TravelMap.GREY];
export const glyph = (t) => { const [g, c] = look(t.type); return `<span class="glyph" style="${window.TravelMap.paint(c)}" title="${esc(t.type)}">${esc(g)}</span>`; };
export const hay = (t) => (t._hay ??= norm([t.title, t.country, t.region, t.prefecture, t.content, t.memo, ...t.tags, ...t.sources.map((x) => x.title)].join(' ')));

const f = { q: '', tags: new Set(), ...noPlace() };
const page = () => $('#page');
let pick = null, shown = [];         // 勾選、目前的清單

export function show() {
  page().innerHTML = `<div class="tippage"><h1>旅遊tips</h1>
    <div class="qhead" role="search" aria-label="查詢條件"><div class="tipbar"><div class="search grow">${SEARCH_ICON}<input type="search" id="t-q" placeholder="搜尋標題、內容、標籤、資料來源…" aria-label="搜尋旅遊tips" value="${esc(f.q)}"></div><button type="button" class="btn narrow" data-fold>查詢條件</button>${placeFilter('t')}</div>
    <div class="chips" id="t-chips" role="group" aria-label="標籤"></div>
    <div class="row tipcount">${ALL}<b id="t-n" aria-live="polite"></b><button class="link" id="t-reset">清除篩選</button><span class="grow"></span><button class="btn small main" id="t-add">＋ 新增</button></div></div>
    <div class="tips" id="t-list"></div>${BAR}</div>`;
  pick = multi({ root: '#page', unit: '則', label: '加入專案', get: (id) => S.tipById.has(+id), shown: () => shown, go: (b, ids, done) => detail.addMenu(b, ids.map(Number), 'tips', done) });
  const changed = bindHead(render);
  $('#t-add').addEventListener('click', () => edit(null));
  $('#t-q').addEventListener('input', debounce((e) => { f.q = e.target.value; changed(); }));
  bindPlaceFilter('t', f, changed);
  $('#t-chips').addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; const t = b.dataset.tag; f.tags.has(t) ? f.tags.delete(t) : f.tags.add(t); changed(); });
  $('#t-reset').addEventListener('click', () => { reset(); changed(); });
  $('#t-list').addEventListener('click', (e) => {
    if (e.target.closest('[data-new]')) return edit(null);
    if (pick.click(e)) return;
    const card = e.target.closest('[data-id]'); if (!card) return;
    const t = S.tipById.get(+card.dataset.id), a = e.target.closest('[data-a]')?.dataset.a || 'view';
    ({ view: () => view(t.id), edit: () => edit(t), delete: () => remove(t) })[a]();
  });
  render();
}
export function refresh() { render(); }

function reset() { f.q = ''; clearPlace(f); f.tags.clear(); $('#t-q').value = ''; render(); }

function filter(skip) {
  const ok = matcher(f.q);
  return S.tips.filter((t) => (skip === 'tags' || !f.tags.size || t.tags.some((x) => f.tags.has(x))) && inPlace(t, f, skip) && ok(hay(t)));
}

function render() {
  checkPlace(f); checkTags('tips', f.tags);
  const list = shown = filter().sort((a, b) => b.id - a.id);        // 新加入的排前面
  drawPlaceFilter('t', f, filter);
  $('#t-chips').innerHTML = tagChips('tips', f.tags, countTags(filter('tags')));
  $('#t-n').textContent = `${list.length} 則`;
  $('#t-reset').hidden = !(f.q || f.country || f.tags.size);
  $('#t-list').innerHTML = list.map(card).join('')
    || (S.tips.length ? '<div class="empty"><p>沒有符合條件的旅遊tips。</p></div>'
      : '<div class="empty"><p>還沒有旅遊tips。沒有固定地點的資訊都可以放在這裡，例如交通票券、訂房技巧、好用的 App、費用估算。</p><button class="btn main" data-new>＋ 新增第一則</button></div>');
  pick.draw();
}
const tagList = (t) => t.tags.filter((x) => x !== t.type).map((x) => tagLabel('tips', x)).join(' ');
const kind = (t) => esc([t.type, place(t)].filter(Boolean).join('　'));
const card = (t) => `<article class="tip${pick.cls(t)}" data-id="${t.id}"><div class="row">${pick.check(t)}${glyph(t)}<span class="meta">${kind(t)}</span></div>
    <h3><button type="button" data-a="view">${esc(t.title)}</button></h3>
    <p class="txt">${esc(t.content || t.memo)}</p>
    <p class="meta">${[tagList(t), ...t.projects.map((p) => `<span class="tag proj">${esc(p.name)}</span>`)].filter(Boolean).join(' ')}</p>
    <p class="meta">${t.sources.length ? `資料來源 ${t.sources.length} 個` : ''}</p>
    <div class="row"><button class="btn small" data-a="view">檢視</button><button class="btn small" data-a="edit">編輯</button><button class="btn small danger" data-a="delete">刪除</button></div></article>`;

/* ---------- 檢視 ---------- */
export async function view(id) {
  const t = S.tipById.get(id);
  if (!t) return;
  const project = S.view === 'plan' && S.projects.find((p) => p.id === S.projectId && p.tips.includes(id));      // 從專案裡打開時，可以移出專案
  let next = null;
  await openDialog({
    title: t.title, wide: true, cancel: '關閉', submit: project ? '移出專案' : '加入專案', danger: !!project,
    body: `<div class="tipview"><div class="row">${glyph(t)}<span class="meta">${kind(t)}</span> ${tagList(t)}</div>
      ${t.content ? `<section><p>${esc(t.content)}</p></section>` : ''}
      ${t.memo ? `<section><h3>備註</h3><p>${esc(t.memo)}</p></section>` : ''}
      <section><h3>資料來源</h3>${t.sources.length ? `<ul class="src">${t.sources.map((x) => detail.sourceLink(x, t.title)).join('')}</ul>` : '<p class="hint">沒有資料來源</p>'}</section>
      ${t.projects.length ? `<section><h3>已加入的旅遊規劃專案</h3>${t.projects.map((p) => `<a href="#plan/${p.id}">${esc(p.name)}</a>`).join('、')}</section>` : ''}
      <section>${detail.credit(t)}<details><summary>更新紀錄</summary><ul class="log"></ul></details></section></div>`,
    onOpen(form, d) {
      $('footer', d).insertAdjacentHTML('afterbegin', `<span class="grow"><button type="button" class="btn" data-do="edit">編輯</button> ${project ? '' : '<button type="button" class="btn danger" data-do="delete">刪除</button>'}</span>`);
      $$('[data-do]', d).forEach((b) => b.addEventListener('click', () => { next = b.dataset.do; d.close(); }));
      $$('a[href^="#"]', d).forEach((a) => a.addEventListener('click', () => d.close()));
      $('details', d).addEventListener('toggle', (e) => { if (e.target.open) detail.loadLog(`tips/${id}`, $('.log', d)); }, { once: true });
    },
    onSubmit(form, d) { if (project) next = 'leave'; else { detail.addMenu($('footer .main', d), [id], 'tips', () => d.close()); return false; } },
  });
  if (next === 'edit') await edit(t, true);
  if (next === 'delete') await remove(t);
  if (next === 'leave') await takeOut(project, [], [t.key]);
}

async function remove(t) {
  const used = t.projects.length ? `<p class="warn" style="margin-top:10px">這則 tips 也會從 ${t.projects.length} 個旅遊規劃專案中移除：${t.projects.map((p) => esc(p.name)).join('、')}</p>` : '';
  if (!await confirmBox('刪除旅遊tips', `<p>要刪除「${esc(t.title)}」嗎？刪除後無法在畫面上復原。</p>${used}`, '刪除')) return;
  await attempt(async () => { await api('DELETE', `tips/${t.id}`); await reloadAll(); toast('已刪除'); });
}

/* ---------- 新增／編輯 ---------- */
async function edit(t, back) {
  const v = t || { title: '', country: '', region: '', prefecture: '', content: '', memo: '', tags: [], sources: [] };
  const saved = await openDialog({
    title: t ? '編輯旅遊tips' : '新增旅遊tips', wide: true,
    body: `<div class="fields"><div class="f"><label for="t-title">標題（必填）</label><input type="text" id="t-title" name="tt" maxlength="200" value="${esc(v.title)}" placeholder="例：JR PASS 怎麼買最划算"></div>
      ${tagField('tips', v.tags)}
      ${placeFields()}
      <div class="f"><label for="t-content">內容</label><textarea id="t-content" name="content" style="min-height:190px">${esc(v.content)}</textarea></div>
      <div class="f"><label for="t-memo">備註</label><textarea id="t-memo" name="memo" style="min-height:58px" placeholder="自己的筆記">${esc(v.memo)}</textarea></div>
      ${detail.sourceFields(v.sources)}</div>`,
    onOpen(form, d) {
      bindPlaceFields(form, v); bindTags(d, 'tips', v.tags); detail.bindSources(d);
      if (!t) form.tt.focus();
    },
    async onSubmit(form) {
      const data = { title: form.tt.value, ...readPlace(form), content: form.content.value, memo: form.memo.value, tags: readTags(form, 'tips'), sources: detail.readSources(form) };
      if (t) return saveChanges(`tips/${t.id}`, t, data);
      const r = await api('POST', 'tips', data);
      if (!r.similar) return r;
      const go = await confirmBox('可能重複', `<p>已經有相似的旅遊tips：</p><ul style="padding-left:22px">${r.similar.map((x) => `<li>${esc(x.title)}</li>`).join('')}</ul>`, '仍要新增', false);
      return go ? api('POST', 'tips', { ...data, force: true }) : false;
    },
  });
  if (saved) await attempt(async () => {
    await reloadAll(); toast('已儲存');
    if (!t && S.view === 'tips' && !filter().some((x) => x.id === saved.id)) reset();      // 新增的不符合目前篩選時，清掉篩選才看得到
  });
  if (back) await view(t.id);
}
