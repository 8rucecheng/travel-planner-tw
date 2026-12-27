/* 共用選項（國家 → 地區 → 縣市）與標籤：查詢條件、表單欄位、新增與編輯的對話框。
   「旅遊資訊瀏覽」「旅遊tips」「旅遊成員提案」的查詢與表單，以及「設定」的管理頁籤都用這裡的內容。 */
import { $, $$, ADD, api, attempt, confirmBox, enableAdd, esc, openDialog, options, toast } from './ui.js';
import { S, mainTag, refresh as reloadAll } from './main.js';
import { look as tipLook } from './tips.js';

const TM = window.TravelMap;
export const PLACE = ['country', 'region', 'prefecture'];
export const LABEL = { country: '國家', region: '地區', prefecture: '縣市' };
export const KIND = { spots: '旅遊資訊瀏覽', tips: '旅遊tips', members: '旅遊成員提案' };
export const noun = (kind) => (kind === 'members' ? '旅遊成員' : '標籤');
const above = (level) => PLACE[PLACE.indexOf(level) - 1], below = (level) => PLACE.slice(PLACE.indexOf(level) + 1);

/* ---------- 選項的上下層 ---------- */
export const children = (level, parentId = null) => S.places.filter((p) => p.level === level && p.parent_id === parentId);
/* 依名稱找出某一層的選項，例：find({ country: '日本', region: '九州' }, 'region') */
export function find(v, level) {
  let p = null;
  for (const l of PLACE) {
    p = v[l] ? children(l, p ? p.id : null).find((x) => x.name === v[l]) : null;
    if (!p || l === level) return p || null;
  }
}
/* 選項的完整路徑，例：{ country: '日本', region: '九州', prefecture: '福岡' } */
export function path(p) {
  const out = { country: '', region: '', prefecture: '' };
  for (let x = p; x; x = S.places.find((y) => y.id === x.parent_id)) out[x.level] = x.name;
  return out;
}
const choices = (v, level) => { if (level === 'country') return children(level); const up = find(v, above(level)); return up ? children(level, up.id) : []; };

/* ---------- 可以複選的下拉選單（地區、縣市、天數） ---------- */
export const multiSelect = (id, label) => `<button type="button" class="msel" id="${id}" popovertarget="${id}-pop"><span></span></button><div class="mselpop" id="${id}-pop" popover role="group" aria-label="${label}（可複選）"></div>`;
let opened = null;         // 目前開著的複選清單：[按鈕, 清單]
function position() {
  if (!opened) return;
  const [btn, pop] = opened, r = btn.getBoundingClientRect(), w = Math.max(r.width, 230), room = innerHeight - r.bottom - 14, up = room < 240 && r.top > room;
  Object.assign(pop.style, {
    width: `${w}px`, left: `${Math.max(8, Math.min(r.left, innerWidth - w - 8))}px`, maxHeight: `${Math.min(440, up ? r.top - 14 : room)}px`,
    top: up ? 'auto' : `${r.bottom + 5}px`, bottom: up ? `${innerHeight - r.top + 5}px` : 'auto',
  });
}
addEventListener('scroll', position, true); addEventListener('resize', position);
/* picked：已勾選的鍵值（Set），勾選時直接更新，再呼叫 changed */
export function bindMulti(id, picked, changed) {
  const btn = $(`#${id}`), pop = $(`#${id}-pop`);
  pop.addEventListener('beforetoggle', (e) => { if (e.newState === 'open') { opened = [btn, pop]; position(); } else if (opened?.[1] === pop) opened = null; });
  pop.addEventListener('change', (e) => { const k = e.target.dataset.k; e.target.checked ? picked.add(k) : picked.delete(k); changed(); });
  pop.addEventListener('click', (e) => { if (e.target.closest('[data-all]')) { picked.clear(); changed(); } });
}
/* list：[{ k 鍵值, name, n 筆數, group 分組標題, note 補充 }]；none：沒有選項時按鈕上的文字 */
export function drawMulti(id, { label, list, picked, none }) {
  const btn = $(`#${id}`), pop = $(`#${id}-pop`), on = list.filter((x) => picked.has(x.k));
  const text = !list.length ? none : !on.length ? `全部${label}` : on.length === 1 ? `${on[0].name}（${on[0].n}）` : on.length === 2 ? `${on[0].name}、${on[1].name}` : `${on[0].name}等 ${on.length} 個`;
  $('span', btn).textContent = text;
  btn.title = on.length > 1 ? on.map((x) => x.name).join('、') : '';
  btn.setAttribute('aria-label', `${label}（可複選）：${on.length ? on.map((x) => x.name).join('、') : text}`);
  btn.disabled = !list.length;
  // 重畫清單時保留捲動位置與鍵盤焦點，才能連續勾選
  const had = pop.contains(document.activeElement), focus = had && document.activeElement.dataset.k, top = pop.scrollTop;
  pop.innerHTML = `<button type="button" class="link" data-all ${on.length ? '' : 'disabled'}>全部${label}</button>` + list.map((x, i) => `${x.group && x.group !== list[i - 1]?.group ? `<h4>${esc(x.group)}</h4>` : ''}<label><input type="checkbox" data-k="${esc(x.k)}"${picked.has(x.k) ? ' checked' : ''}><span class="grow">${esc(x.name)}${x.note ? `　<small>${esc(x.note)}</small>` : ''}</span><em>${x.n}</em></label>`).join('');
  pop.scrollTop = top;
  if (had) ($$('input', pop).find((i) => i.dataset.k === focus) || $('input', pop))?.focus({ preventScroll: true });
  if (!list.length && pop.matches(':popover-open')) pop.hidePopover();
}

/* ---------- 查詢條件：國家單選，地區與縣市可以複選 ---------- */
const MULTI = ['region', 'prefecture'];
/* 縣市的鍵值包含地區，因為不同地區可以有同名的縣市（例：富士山與中部北陸都有靜岡） */
const keyOf = (v, level) => (level === 'prefecture' ? `${v.region}\n${v.prefecture}` : v[level]);
export const noPlace = () => ({ country: '', region: new Set(), prefecture: new Set() });
export const clearPlace = (f) => { f.country = ''; for (const l of MULTI) f[l].clear(); };
/* 目前可以選的地區或縣市：地區看國家，縣市看已選的地區 */
function listed(f, level) {
  const country = find({ country: f.country }, 'country'), regions = country ? children('region', country.id) : [];
  return level === 'region' ? regions : regions.filter((r) => f.region.has(r.name)).flatMap((r) => children('prefecture', r.id));
}
/* skip：計算某一層各選項的筆數時，不套用那一層與下層的條件 */
export function inPlace(x, f, skip) {
  const n = PLACE.includes(skip) ? PLACE.indexOf(skip) : 3;
  return (n < 1 || !f.country || x.country === f.country) && MULTI.every((l, i) => n < i + 2 || !f[l].size || f[l].has(keyOf(x, l)));
}
/* 清掉已經不能選的條件：取消地區後它底下的縣市，或被改名、刪除的選項。查詢前先呼叫 */
export function checkPlace(f) {
  if (f.country && !find({ country: f.country }, 'country')) f.country = '';
  for (const l of MULTI) { const ok = new Set(listed(f, l).map((p) => keyOf(path(p), l))); for (const k of f[l]) if (!ok.has(k)) f[l].delete(k); }
}

export const placeFilter = (id) => `<select id="${id}-country" aria-label="國家"></select>` + MULTI.map((l) => multiSelect(`${id}-${l}`, LABEL[l])).join('');
export function bindPlaceFilter(id, f, changed) {
  $(`#${id}-country`).addEventListener('change', (e) => { clearPlace(f); f.country = e.target.value; changed(); });
  for (const l of MULTI) bindMulti(`${id}-${l}`, f[l], changed);
}
export function drawPlaceFilter(id, f, filter) {
  const count = (l) => filter(l).reduce((m, x) => { const k = keyOf(x, l); return m.set(k, (m.get(k) || 0) + 1); }, new Map());
  const byCountry = count('country');
  $(`#${id}-country`).innerHTML = '<option value="">全部國家</option>' + children('country').map((p) => `<option value="${esc(p.name)}"${p.name === f.country ? ' selected' : ''}>${esc(p.name)}（${byCountry.get(p.name) || 0}）</option>`).join('');
  for (const l of MULTI) {
    const n = count(l), groups = l === 'prefecture' && f.region.size > 1, upSet = l === 'region' ? f.country : f.region.size;
    drawMulti(`${id}-${l}`, {
      label: LABEL[l], picked: f[l], none: upSet ? `沒有${LABEL[l]}選項` : `${LABEL[l]}（先選${LABEL[above(l)]}）`,
      list: listed(f, l).map((p) => { const v = path(p), k = keyOf(v, l); return { k, name: p.name, group: groups ? v.region : '', n: n.get(k) || 0 }; }),
    });
  }
}

/* ---------- 表單欄位 ---------- */
/* must：旅遊資訊的國家、地區、縣市必填。pre：同一個表單有好幾組欄位時，欄位名稱的開頭 */
export const placeFields = (must, pre = '') => PLACE.map((l) => `<div class="f t"><label for="e-${pre}${l}">${LABEL[l]}${must ? '（必填）' : ''}</label><select id="e-${pre}${l}" name="${pre}${l}"></select></div>`).join('');
export const readPlace = (form, pre = '') => Object.fromEntries(PLACE.map((l) => [l, form[pre + l].value]));
export function bindPlaceFields(form, v, must, pre = '') {
  const el = Object.fromEntries(PLACE.map((l) => [l, form[pre + l]]));
  let now = { country: v.country, region: v.region, prefecture: v.prefecture };
  const draw = () => {
    for (const l of PLACE) {
      const up = above(l), ready = !up || now[up];
      el[l].innerHTML = options(choices(now, l).map((p) => p.name), now[l], ready ? `新增${LABEL[l]}…` : '', !ready ? `先選${LABEL[up]}` : must ? `請選擇${LABEL[l]}` : '未指定');
      el[l].disabled = !ready;
    }
  };
  for (const l of PLACE) el[l].addEventListener('change', async () => {
    if (el[l].value === ADD) {
      el[l].value = now[l];
      const made = await placeDialog(l, null, l === 'country' ? null : find(now, above(l))?.id);
      if (made) now = path(made);
    } else {
      now[l] = el[l].value;
      for (const x of below(l)) { const list = must && now[above(x)] ? choices(now, x) : []; now[x] = list.length === 1 ? list[0].name : ''; }      // 只有一個選項時直接選好，例：東京
    }
    draw();
  });
  draw();
}

/* 標籤的 [圖示字, 顏色]。旅遊成員用名字的第一個字 */
const lookOf = (kind, name) => {
  if (kind !== 'members') return kind === 'spots' ? TM.typeOf(name) : tipLook(name);
  const t = S.tags.members.find((x) => x.name === name);
  return [[...name][0].toUpperCase(), t?.color || t?.base || TM.GREY];
};
/* 卡片與清單上的標籤：灰底加一個色塊；旅遊成員整塊上色，才容易看出是誰提的。color：顏色還沒儲存時的預覽 */
export const tagLabel = (kind, name, color) => `<span class="tag ${kind === 'members' ? 'who' : 'mark'}" style="${TM.paint(color || lookOf(kind, name)[1])}">${esc(name)}</span>`;
export const memberTag = (name) => tagLabel('members', name);
/* 一筆資料的所有標籤（提案有兩種）。skip：已經用圖示表示的那一個 */
export const tagLabels = (x, skip) => [...x.tags.map((t) => ['spots', t]), ...(x.tip_tags || []).filter((t) => !x.tags.includes(t)).map((t) => ['tips', t])].filter(([, t]) => t !== skip).map(([k, t]) => tagLabel(k, t));
export const tagGlyph = (kind, name) => { const [g, c] = lookOf(kind, name); return `<span class="glyph" style="${TM.paint(c)}">${esc(g)}</span>`; };
/* 標籤按鈕：篩選條件與表單共用。n 是筆數，表單不顯示 */
export const tagChip = (kind, name, on, n) => { const [g, c] = lookOf(kind, name); return `<button type="button" class="chip" data-tag="${esc(name)}" style="${TM.paint(c)}" aria-pressed="${on}"${n === 0 && !on ? ' disabled' : ''}><i>${esc(g)}</i>${esc(name)}${n === undefined ? '' : `<em>${n}</em>`}</button>`; };
export const tagChips = (kind, picked, counts) => S.tags[kind].map((t) => tagChip(kind, t.name, picked.has(t.name), counts.get(t.name) || 0)).join('');
export const countTags = (list, key = 'tags') => list.reduce((m, x) => { for (const t of x[key]) m.set(t, (m.get(t) || 0) + 1); return m; }, new Map());
/* 標籤被改名或刪除後，清掉已經不存在的條件。查詢前先呼叫 */
export const checkTags = (kind, picked) => { for (const t of picked) if (!S.tags[kind].some((x) => x.name === t)) picked.delete(t); };

/* 選標籤的欄位。label：引用別處的標籤時用的名稱（旅遊成員提案引用旅遊資訊與旅遊tips 的標籤），只能選、不能新增 */
export const tagField = (kind, picked, label) => `<div class="f"><span class="lab">${label || noun(kind)}（可複選）</span><div class="tagpick" data-kind="${kind}">${S.tags[kind].map((t) => tagChip(kind, t.name, picked.includes(t.name))).join('')}${label ? '' : `<button type="button" class="tagbtn add" data-newtag>＋ 新增${noun(kind)}…</button>`}</div>${label || kind === 'members' ? '' : '<small data-main></small>'}</div>`;
/* 記住選取的順序，因為最先選的標籤決定圖示 */
export function bindTags(d, kind, picked) {
  const box = $(`.tagpick[data-kind=${kind}]`, d), list = box.picked = [...picked], main = $('[data-main]', box.parentElement);
  const hint = () => { if (main) main.textContent = list.length ? `${kind === 'spots' ? '地圖' : '卡片'}圖示：${mainTag(kind, list)}${list.length > 1 ? '（以最先選的為準）' : ''}` : ''; };
  box.addEventListener('click', async (e) => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.tag) {
      const on = b.getAttribute('aria-pressed') !== 'true';
      b.setAttribute('aria-pressed', on);
      on ? list.push(b.dataset.tag) : list.splice(list.indexOf(b.dataset.tag), 1);
      return hint();
    }
    const made = await tagDialog(kind);
    if (made) { b.insertAdjacentHTML('beforebegin', tagChip(kind, made.name, true)); list.push(made.name); hint(); }
  });
  hint();
}
export const readTags = (form, kind) => [...$(`.tagpick[data-kind=${kind}]`, form).picked];

/* ---------- 新增、編輯、刪除 ---------- */
const all = () => [...S.spots, ...S.tips, ...S.proposals];
export const placeUse = (p) => { const v = path(p); return all().filter((x) => PLACE.every((l) => !v[l] || x[l] === v[l])).length; };
const USE = { spots: [['spots', 'tags'], ['proposals', 'tags']], tips: [['tips', 'tags'], ['proposals', 'tip_tags']], members: [['proposals', 'members']] };      // 每種標籤用在哪些資料的哪個欄位
export const tagUse = (kind, name) => USE[kind].reduce((n, [list, key]) => n + S[list].filter((x) => x[key].includes(name)).length, 0);
const done = (r) => toast(r.updated ? `已儲存，一起更新了 ${r.updated} 筆資料` : '已儲存');

/* 回傳新增或修改後的選項；取消回傳 null。parentId 是預先選好的上一層 */
export async function placeDialog(level, item, parentId) {
  const up = above(level), name = (p) => Object.values(path(p)).filter(Boolean).join('／'), used = item ? placeUse(item) : 0;
  const parents = () => S.places.filter((p) => p.level === up), chosen = item?.parent_id ?? parentId ?? (parents().length === 1 ? parents()[0].id : '');
  const r = await openDialog({
    title: `${item ? '編輯' : '新增'}${LABEL[level]}`,
    body: `<div class="fields"><div class="f"><label for="o-name">${LABEL[level]}名稱（必填）</label><input id="o-name" name="nm" type="text" maxlength="50" value="${esc(item?.name)}"></div>
      ${up ? `<div class="f"><label for="o-up">關聯${LABEL[up]}（必填）</label><select id="o-up" name="up"><option value="">請選擇${LABEL[up]}</option>${parents().map((p) => `<option value="${p.id}"${p.id === chosen ? ' selected' : ''}>${esc(name(p))}</option>`).join('')}<option value="${ADD}">＋ 新增${LABEL[up]}…</option></select></div>` : ''}
      ${used ? `<p class="f hint">目前有 ${used} 筆資料使用這個選項，修改後會一起更新。</p>` : ''}</div>`,
    onOpen(f) {
      if (up) enableAdd(f.up, async () => { const made = await placeDialog(up, null); return made && { value: made.id, text: name(made) }; });
      f.nm.focus();
    },
    async onSubmit(f) {
      const data = { level, name: f.nm.value, parent_id: up ? +f.up.value || null : null };
      return item ? { ...await api('PUT', `places/${item.id}`, data), id: item.id } : api('POST', 'places', data);
    },
  });
  if (!r) return null;
  await attempt(reloadAll); done(r);
  return S.places.find((p) => p.id === r.id) || null;
}
/* 標籤的顏色：上排較深、下排較亮，也可以自訂。base：預設的顏色 */
const COLORS = [['紅', '#B4382A'], ['橘', '#A85D00'], ['黃褐', '#7A6A12'], ['綠', '#3B7A2A'], ['藍綠', '#187C8B'], ['藍', '#2565A8'], ['靛', '#3A4A8F'], ['紫', '#7450A0'], ['紫紅', '#A03F78'], ['灰', '#5B6470'],
  ['亮紅', '#EF7A6D'], ['亮橘', '#F2994A'], ['黃', '#F2C94C'], ['亮綠', '#8BC34A'], ['青', '#35C6A0'], ['水藍', '#4DC4D6'], ['亮藍', '#5AA9F0'], ['亮紫', '#A58BF0'], ['粉紅', '#EE86B7'], ['淺灰', '#C4CDD5']];
const colorOf = (f) => (f.hue.value === 'own' ? f.own.value.toUpperCase() : f.hue.value);
function colorField(color, base) {
  const own = color && !COLORS.some(([, c]) => c === color), radio = (v, on) => `<input type="radio" name="hue" value="${v}"${on ? ' checked' : ''}`;
  return `<div class="f"><span class="lab" id="o-cl">顏色</span><div role="radiogroup" aria-labelledby="o-cl"><div class="swatches">${COLORS.map(([n, c]) => `<label title="${n}" style="${TM.paint(c)}">${radio(c, c === color)} aria-label="${n}"></label>`).join('')}</div>
    <div class="row swrow"><label class="check">${radio('', !color)}>預設<i class="dot" style="--c:${base}"></i></label><label class="check">${radio('own', own)}>自訂</label><input type="color" name="own" value="${(color || base).toLowerCase()}" aria-label="自訂的顏色"></div></div>
    <div class="row swpre"><small>預覽</small><span data-pre></span></div></div>`;
}
/* 新增或編輯標籤。固定標籤只能改顏色 */
export async function tagDialog(kind, item) {
  const used = item ? tagUse(kind, item.name) : 0, only = !!item?.fixed, base = item?.base || (kind === 'members' ? TM.dayColor(S.tags.members.length + 1) : TM.GREY);
  const icon = item?.look && lookOf(kind, item.name)[0];
  const r = await openDialog({
    title: only ? `「${item.name}」的顏色` : `${item ? '編輯' : '新增'}${noun(kind)}`,
    body: `<div class="fields">${only ? '' : `<div class="f"><label for="o-tag">${kind === 'members' ? '名字' : '標籤名稱'}（必填）</label><input id="o-tag" name="nm" type="text" maxlength="50" value="${esc(item?.name)}"></div>`}
      ${colorField(item?.color || '', base)}
      <p class="f hint">${only ? '這是固定標籤，只能改顏色。' : `用在「${KIND[kind]}」${kind === 'members' ? '，記錄是誰提的' : '，「旅遊成員提案」也會引用'}。`}${used ? `目前有 ${used} 筆資料使用，修改後會一起更新。` : ''}</p></div>`,
    onOpen(f, d) {
      const draw = () => {
        const c = colorOf(f) || base, name = only ? item.name : f.nm.value.trim() || noun(kind), g = icon || [...name][0].toUpperCase();
        const chip = (on) => `<span class="chip" style="${TM.paint(c)}" aria-pressed="${on}"><i>${esc(g)}</i>${esc(name)}</span>`;
        $('[data-pre]', d).innerHTML = `${chip(false)}${chip(true)}${tagLabel(kind, name, c)}`;
      };
      f.own.addEventListener('input', () => { f.hue.value = 'own'; draw(); });
      f.own.addEventListener('click', () => { f.hue.value = 'own'; draw(); });
      f.addEventListener('input', draw); draw();
      if (!only) f.nm.focus();
    },
    async onSubmit(f) {
      const data = { color: colorOf(f), ...(only ? {} : { name: f.nm.value }) };
      return item ? { ...await api('PUT', `tags/${item.id}`, data), id: item.id } : api('POST', 'tags', { kind, ...data });
    },
  });
  if (!r) return null;
  await attempt(reloadAll); done(r);
  return S.tags[kind].find((t) => t.id === r.id) || null;
}

const backupNote = '<p class="hint" style="margin-top:10px">刪除前會先自動備份到 data/backups 資料夾。</p>';
/* 旅遊資訊一定要有國家、地區、縣市，所以刪除使用中的選項時，要先選好改成哪一個 */
export async function removePlace(p) {
  const v = path(p), hit = (x) => PLACE.every((l) => !v[l] || x[l] === v[l]), spots = S.spots.filter(hit).length, tips = S.tips.filter(hit).length, ideas = S.proposals.filter(hit).length;
  const kids = S.places.filter((x) => x.id !== p.id && hit(path(x))).length, used = [spots && `${spots} 筆旅遊資訊`, tips && `${tips} 則旅遊tips`, ideas && `${ideas} 筆旅遊成員提案`].filter(Boolean).join('、');
  const under = PLACE.slice(PLACE.indexOf(p.level)).map((l) => LABEL[l]).join('、');
  const ok = await openDialog({
    title: `刪除${LABEL[p.level]}`, submit: '刪除', danger: true,
    body: `<p>要刪除${LABEL[p.level]}「${esc(p.name)}」嗎？</p>${kids ? `<p class="warn" style="margin-top:10px">底下的 ${kids} 個選項也會一起刪除。</p>` : ''}
      ${spots ? `<p style="margin:12px 0 10px">有 ${used}使用這個選項，請選擇要改成：</p><div class="fields">${placeFields(true)}</div>` : used ? `<p class="warn" style="margin-top:10px">有 ${used}使用這個選項。資料會保留，但${under}會變成空白。</p>` : ''}${used ? backupNote : ''}`,
    onOpen(f) { if (spots) bindPlaceFields(f, { country: p.level === 'country' ? '' : v.country, region: p.level === 'prefecture' ? v.region : '', prefecture: '' }, true); },
    async onSubmit(f) { return api('DELETE', `places/${p.id}`, spots ? { to: readPlace(f) } : {}); },
  });
  if (ok) await attempt(async () => { await reloadAll(); toast(ok.updated ? `已刪除，一起更新了 ${ok.updated} 筆資料` : '已刪除'); });
}
/* 整併：用到這個標籤的資料改用另一個標籤，再把這個標籤從清單移除 */
export async function mergeTag(kind, t) {
  const n = tagUse(kind, t.name);
  const ok = await openDialog({
    title: `整併${noun(kind)}`, submit: '整併',
    body: `<p>把「${esc(t.name)}」${n ? `（使用中 ${n} 筆）` : '（尚未使用）'}併入：</p>
      <div class="fields" style="margin-top:10px"><div class="f"><label for="m-to">${noun(kind)}</label><select id="m-to" name="to"><option value="">請選擇${noun(kind)}</option>${S.tags[kind].filter((x) => x.id !== t.id).map((x) => `<option value="${x.id}">${esc(x.name)}</option>`).join('')}<option value="${ADD}">＋ 新增${noun(kind)}…</option></select></div></div>
      <p class="hint" style="margin-top:10px">用到「${esc(t.name)}」的資料會改用選擇的${noun(kind)}，「${esc(t.name)}」會從清單移除。${n ? '整併前會先自動備份到 data/backups 資料夾。' : ''}</p>`,
    onOpen(f) { enableAdd(f.to, async () => { const made = await tagDialog(kind); return made && { value: made.id, text: made.name }; }); },
    async onSubmit(f) { if (!+f.to.value) throw new Error(`請選擇要併入的${noun(kind)}`); return api('DELETE', `tags/${t.id}`, { into: +f.to.value }); },
  });
  if (ok) await attempt(async () => { await reloadAll(); toast(ok.updated ? `已整併，一起更新了 ${ok.updated} 筆資料` : '已整併'); });
}
export async function removeTag(kind, t) {
  const used = tagUse(kind, t.name);
  if (!await confirmBox(`刪除${noun(kind)}`, `<p>要刪除${noun(kind)}「${esc(t.name)}」嗎？</p>${used ? `<p class="warn" style="margin-top:10px">有 ${used} 筆資料使用。資料會保留，只拿掉這個${noun(kind)}；想改用其他${noun(kind)}，請按「整併」。</p>${backupNote}` : ''}`, '刪除')) return;
  await attempt(async () => { await api('DELETE', `tags/${t.id}`); await reloadAll(); toast('已刪除'); });
}
