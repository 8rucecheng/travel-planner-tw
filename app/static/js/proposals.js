/* 旅遊成員提案：一起旅遊的人平常提出想去的地方，版面與操作和「旅遊tips」相同。
   欄位和旅遊資訊一樣；標籤引用旅遊資訊與旅遊tips 的（只能選），另外有自己的標籤「旅遊成員」。
   決定要去的可以直接加入旅遊規劃專案；自己也喜歡的可以新增至「旅遊資訊瀏覽」「旅遊tips」（複製一份，提案保留） */
import { $, $$, SEARCH_ICON, api, attempt, bindHead, confirmBox, debounce, esc, matcher, norm, openDialog, toast } from './ui.js';
import { S, refresh as reloadAll } from './main.js';
import * as detail from './detail.js';
import * as tips from './tips.js';
import { takeOut } from './plan.js';
import { place } from './explore.js';
import { PLACE, bindPlaceFields, bindPlaceFilter, checkPlace, checkTags, clearPlace, countTags, drawPlaceFilter, inPlace, memberTag, noPlace, placeFields, placeFilter, readPlace, tagChips, tagLabels } from './options.js';
import { ALL, BAR, multi } from './multi.js';

const CHIPS = [['members', 'members', '旅遊成員'], ['spots', 'tags', '旅遊資訊標籤'], ['tips', 'tip_tags', '旅遊tips標籤']];      // 三列標籤：[種類, 欄位, 名稱]
export const TO = { spots: ['spot_id', '旅遊資訊瀏覽'], tips: ['tip_id', '旅遊tips'] };                                              // 可以複製過去的地方：[記錄是哪一筆的欄位, 名稱]
const STATES = [['open', '尚未採用', (p) => !p.spot_id && !p.tip_id && !p.projects.length], ['project', '已加入旅遊規劃專案', (p) => p.projects.length], ['spots', '已新增至旅遊資訊瀏覽', (p) => p.spot_id], ['tips', '已新增至旅遊tips', (p) => p.tip_id]];
const f = { q: '', state: '', members: new Set(), spots: new Set(), tips: new Set(), ...noPlace() };
const page = () => $('#page');
let pick = null, shown = [];         // 勾選、目前的清單

const look = (p) => (p.tags.length || !p.tip_tags.length ? window.TravelMap.typeOf(p.type) : tips.look(p.type));
export const glyph = (p) => { const [g, c] = p.type ? look(p) : ['提', window.TravelMap.GREY]; return `<span class="glyph" style="${window.TravelMap.paint(c)}" title="${esc(p.type)}">${esc(g)}</span>`; };
export const hay = (p) => (p._hay ??= norm([p.name, p.name_local, p.country, p.region, p.prefecture, p.note, p.memo, ...p.members, ...p.tags, ...p.tip_tags, ...p.sources.map((x) => x.title)].join(' ')));

/* id：從異動紀錄點過來時，直接打開這一筆 */
export function show(id) {
  page().innerHTML = `<div class="tippage"><h1>旅遊成員提案</h1>
    <div class="qhead" role="search" aria-label="查詢條件"><div class="tipbar"><div class="search grow">${SEARCH_ICON}<input type="search" id="o-q" placeholder="搜尋名稱、說明、標籤、旅遊成員、資料來源…" aria-label="搜尋旅遊成員提案" value="${esc(f.q)}"></div><button type="button" class="btn narrow" data-fold>查詢條件</button>${placeFilter('o')}<select id="o-state" aria-label="狀態"></select></div>
    ${CHIPS.map(([kind, , label]) => `<div class="chiprow"><b>${label}</b><div class="chips" data-kind="${kind}" role="group" aria-label="${label}"></div></div>`).join('')}
    <div class="row tipcount">${ALL}<b id="o-n" aria-live="polite"></b><button class="link" id="o-reset">清除篩選</button><span class="grow"></span><button class="btn small main" id="o-add">＋ 新增</button></div></div>
    <div class="tips" id="o-list"></div>${BAR}</div>`;
  pick = multi({ root: '#page', label: '加入到…', get: (key) => S.proposalById.has(+key), shown: () => shown, go: (b, ids, done) => detail.addMenu(b, ids.map(Number), 'proposals', done) });
  const changed = bindHead(render);
  $('#o-add').addEventListener('click', () => edit(null));
  $('#o-q').addEventListener('input', debounce((e) => { f.q = e.target.value; changed(); }));
  bindPlaceFilter('o', f, changed);
  $('#o-state').addEventListener('change', (e) => { f.state = e.target.value; changed(); });
  $$('.chiprow .chips').forEach((el) => el.addEventListener('click', (e) => { const t = e.target.closest('button')?.dataset.tag, on = f[el.dataset.kind]; if (!t) return; on.has(t) ? on.delete(t) : on.add(t); changed(); }));
  $('#o-reset').addEventListener('click', () => { reset(); changed(); });
  $('#o-list').addEventListener('click', (e) => {
    if (e.target.closest('[data-new]')) return edit(null);
    if (pick.click(e)) return;
    const card = e.target.closest('[data-id]'); if (!card) return;
    const p = S.proposalById.get(+card.dataset.id), a = e.target.closest('[data-a]')?.dataset.a || 'view';
    ({ view: () => view(p.id), edit: () => edit(p), delete: () => remove(p) })[a]();
  });
  render();
  if (S.proposalById.has(+id)) view(+id);
}
export function refresh() { render(); }

function reset() { Object.assign(f, { q: '', state: '' }); clearPlace(f); for (const [kind] of CHIPS) f[kind].clear(); $('#o-q').value = ''; render(); }

/* 旅遊資訊與旅遊tips 的標籤算同一組條件（符合任一個就列出），再和旅遊成員、地點、狀態一起篩選。skip：計算筆數時不套用的條件 */
function filter(skip) {
  const ok = matcher(f.q), state = STATES.find(([k]) => k === f.state)?.[2], hit = (p, kind, key) => p[key].some((t) => f[kind].has(t));
  return S.proposals.filter((p) => (skip === 'members' || !f.members.size || hit(p, 'members', 'members'))
    && (skip === 'tags' || !(f.spots.size + f.tips.size) || hit(p, 'spots', 'tags') || hit(p, 'tips', 'tip_tags'))
    && (skip === 'state' || !state || state(p)) && inPlace(p, f, skip) && ok(hay(p)));
}

function render() {
  checkPlace(f); for (const [kind] of CHIPS) checkTags(kind, f[kind]);
  const list = shown = filter().sort((a, b) => b.id - a.id), all = filter('state');        // 新加入的排前面
  drawPlaceFilter('o', f, filter);
  $('#o-state').innerHTML = '<option value="">全部狀態</option>' + STATES.map(([k, t, is]) => `<option value="${k}"${k === f.state ? ' selected' : ''}>${t}（${all.filter(is).length}）</option>`).join('');
  for (const [kind, key] of CHIPS) {
    $(`.chips[data-kind=${kind}]`).innerHTML = tagChips(kind, f[kind], countTags(filter(kind === 'members' ? 'members' : 'tags'), key))
      || '<span class="hint">還沒有旅遊成員。可以在新增提案時加入，或到 <a href="#settings/tags">設定 → 標籤管理</a> 新增</span>';
  }
  $('#o-n').textContent = `${list.length} 筆`;
  $('#o-reset').hidden = !(f.q || f.country || f.state || CHIPS.some(([kind]) => f[kind].size));
  $('#o-list').innerHTML = list.map(card).join('')
    || (S.proposals.length ? '<div class="empty"><p>沒有符合條件的提案。</p></div>'
      : '<div class="empty"><p>還沒有提案。一起旅遊的人提出想去的地方時，先記在這裡；開會討論後，把決定要去的加入旅遊規劃專案。</p><button class="btn main" data-new>＋ 新增第一筆</button></div>');
  pick.draw();
}
const kindLine = (p) => esc([p.type, place(p)].filter(Boolean).join('　'));
const tagList = (p) => [...p.members.map(memberTag), ...tagLabels(p, p.type)].join(' ');
const copied = (p) => Object.values(TO).filter(([col]) => p[col]);
const card = (p) => `<article class="tip${pick.cls(p)}" data-id="${p.id}"><div class="row">${pick.check(p)}${glyph(p)}<span class="meta">${kindLine(p)}</span></div>
    <h3><button type="button" data-a="view">${esc(p.name)}</button></h3>
    <p class="txt">${esc(p.note || p.memo)}</p>
    <p class="meta">${[tagList(p), ...copied(p).map(([, t]) => `<span class="tag got">已新增至${t}</span>`), ...p.projects.map((x) => `<span class="tag proj">${esc(x.name)}</span>`)].filter(Boolean).join(' ')}</p>
    <p class="meta">${p.sources.length ? `資料來源 ${p.sources.length} 個` : ''}</p>
    <div class="row"><button class="btn small" data-a="view">檢視</button><button class="btn small" data-a="edit">編輯</button><button class="btn small danger" data-a="delete">刪除</button></div></article>`;

/* ---------- 檢視 ---------- */
export async function view(id) {
  const p = S.proposalById.get(id);
  if (!p) return;
  const spot = S.byId.get(p.spot_id), tip = S.tipById.get(p.tip_id), got = [spot && ['spots', `<a href="#explore/${spot.id}">${esc(spot.name)}</a>`], tip && ['tips', `<button type="button" class="link" data-do="tip">${esc(tip.title)}</button>`]].filter(Boolean);
  const project = S.view === 'plan' && S.projects.find((x) => x.id === S.projectId && x.tips.includes(p.key));      // 從專案裡打開時，可以移出專案
  let next = null;
  await openDialog({
    title: p.name, wide: true, cancel: '關閉', submit: project ? '移出專案' : '加入到…', danger: !!project,
    body: `<div class="tipview"><div class="row">${glyph(p)}<span class="meta">${kindLine(p)}</span> ${tagList(p)}</div>
      ${p.name_local && p.name_local !== p.name ? `<section><h3>原文名稱</h3><p>${esc(p.name_local)}</p></section>` : ''}
      ${p.note ? `<section><h3>說明</h3><p>${esc(p.note)}</p></section>` : ''}
      ${p.memo ? `<section><h3>備註</h3><p>${esc(p.memo)}</p></section>` : ''}
      <section><h3>資料來源</h3>${p.sources.length ? `<ul class="src">${p.sources.map((x) => detail.sourceLink(x, p.name)).join('')}</ul>` : '<p class="hint">沒有資料來源</p>'}</section>
      ${p.lat == null ? '' : `<section><h3>位置</h3><p>${p.geo_level === '概略' ? '概略位置　' : ''}${p.lat}, ${p.lng}${p.geo_note ? `（${esc(p.geo_note)}）` : ''}　<a href="https://www.google.com/maps/search/?api=1&query=${p.lat},${p.lng}" target="_blank" rel="noopener noreferrer">Google 地圖 ↗</a>（需要網路）</p></section>`}
      ${got.length ? `<section><h3>已新增至</h3>${got.map(([k, html]) => `<div class="row">${TO[k][1]}：${html}<button type="button" class="btn small" data-do="undo-${k}">取消關聯</button></div>`).join('')}</section>` : ''}
      ${p.projects.length ? `<section><h3>已加入的旅遊規劃專案</h3>${p.projects.map((x) => `<a href="#plan/${x.id}">${esc(x.name)}</a>`).join('、')}</section>` : ''}
      <section>${detail.credit(p)}<details><summary>更新紀錄</summary><ul class="log"></ul></details></section></div>`,
    onOpen(form, d) {
      $('footer', d).insertAdjacentHTML('afterbegin', '<span class="grow"><button type="button" class="btn" data-do="edit">編輯</button> <button type="button" class="btn danger" data-do="delete">刪除</button></span>');
      $$('[data-do]', d).forEach((b) => b.addEventListener('click', () => { next = b.dataset.do; d.close(); }));
      $$('a[href^="#"]', d).forEach((a) => a.addEventListener('click', () => d.close()));
      $('details', d).addEventListener('toggle', (e) => { if (e.target.open) detail.loadLog(`proposals/${id}`, $('.log', d)); }, { once: true });
    },
    onSubmit(form, d) { if (project) next = 'out'; else { detail.addMenu($('footer .main', d), [id], 'proposals', () => d.close()); return false; } },
  });
  const undo = next?.startsWith('undo-') && next.slice(5);
  if (undo) { await unlink(p, undo); return view(id); }
  await { edit: () => edit(p, true), delete: () => remove(p), out: () => takeOut(project, [], [p.key]), tip: () => tips.view(p.tip_id) }[next]?.();
}

export async function remove(p) {
  const kept = copied(p).map(([, t]) => `「${t}」`).join('和');
  const used = p.projects.length ? `<p class="warn" style="margin-top:10px">這筆提案也會從 ${p.projects.length} 個旅遊規劃專案中移除：${p.projects.map((x) => esc(x.name)).join('、')}</p>` : '';
  if (!await confirmBox('刪除旅遊成員提案', `<p>要刪除「${esc(p.name)}」嗎？刪除後無法在畫面上復原。</p>${used}${kept ? `<p class="hint">已經新增至${kept}的那一筆會保留。</p>` : ''}`, '刪除')) return;
  await attempt(async () => { await api('DELETE', `proposals/${p.id}`); await reloadAll(); toast('已刪除'); });
}

/* ---------- 新增／編輯 ---------- */
/* 已經有相似的資料時，選擇用既有的那一筆或另外新增。回傳 { id }，另外新增時 id 是 0；取消得到 null */
const choose = (what, list, use) => openDialog({
  title: '可能重複', submit: '確定',
  body: `<p>已經有相似的${what}，要怎麼處理？</p><div class="picks" role="radiogroup" aria-label="處理方式">${list.slice(0, 5).map((x, i) => `<label><input type="radio" name="pick" value="${x.id}"${i ? '' : ' checked'}><span>${use(x)}</span></label>`).join('')}<label><input type="radio" name="pick" value="0"><span>另外新增一筆</span></label></div>`,
  onSubmit: (form) => ({ id: +form.pick.value }),
});
const union = (a, b, key = (x) => x) => [...a, ...b.filter((x) => !a.some((y) => key(y) === key(x)))];
const FORM = {
  path: 'proposals', title: '旅遊成員提案', must: false, tags: [['members', 'members'], ['spots', 'tags', '旅遊資訊標籤'], ['tips', 'tip_tags', '旅遊tips標籤']],
  /* 同一個地方有好幾個人想去：把旅遊成員、資料來源和說明補到原本那一筆 */
  async similar(list, data) {
    const r = await choose('提案', list, (x) => `加到原本的「${esc(x.name)}」${x.members.length ? `（${esc(x.members.join('、'))}）` : ''}`);
    if (!r) return false;
    const old = S.proposalById.get(r.id);
    if (!old) return api('POST', 'proposals', { ...data, force: true });
    const note = data.note.trim();
    return api('PUT', `proposals/${old.id}`, {
      members: union(old.members, data.members), sources: union(old.sources, data.sources, (x) => x.url),
      ...(note && !old.note.includes(note) ? { note: [old.note, note].filter(Boolean).join('\n') } : {}),
    });
  },
  done(saved) { if (S.view === 'proposals' && !filter().some((p) => p.id === saved.id)) reset(); },      // 不符合目前篩選時，清掉篩選才看得到
};
export async function edit(p, back) {
  await detail.edit(p, null, FORM);
  if (back && S.view === 'proposals') await view(p.id);
}

/* ---------- 新增至旅遊資訊瀏覽、旅遊tips：複製一份 ---------- */
/* 可以一次很多筆。能直接新增的就直接新增；只有缺少國家、地區、縣市，或已經有相似資料的，才會打開視窗請使用者確認。完成後執行 done */
export async function copyMany(ids, kind, done) {
  const spot = kind === 'spots', [col, title] = TO[kind], list = ids.map((id) => S.proposalById.get(id)).filter((p) => p && !p[col]), send = (items) => api('POST', 'proposals/copy', { kind, items });
  let similar = {}, r = null;
  if (!await attempt(async () => { ({ similar } = await api('POST', 'proposals/copy', { kind, check: true, items: list.map((p) => ({ id: p.id })) })); })) return;
  const lack = (p) => spot && PLACE.some((l) => !p[l]), ask = list.filter((p) => lack(p) || similar[p.id]), easy = list.filter((p) => !ask.includes(p)).map((p) => ({ id: p.id, force: true }));
  if (ask.length) r = await confirmCopy({ title, ask, easy, similar, lack, send });
  else await attempt(async () => { r = await send(easy); });
  if (!r) return;
  await attempt(reloadAll); done();
  const n = r.made.length;
  toast(`已新增${n > 1 ? ` ${n} 筆` : `「${S.proposalById.get(r.made[0][0])?.name}」`}至「${title}」${r.used ? `（${n > 1 ? `其中 ${r.used} 筆` : ''}使用既有的資料）` : ''}`, false,
    () => attempt(async () => { await api('POST', 'proposals/uncopy', { kind, made: r.made }); await reloadAll(); toast('已復原'); }));
}
/* ask：要確認的提案；easy：可以直接新增的，一起送出；similar：{ 提案 ID: 相似的資料 }；lack：缺少地點嗎 */
function confirmCopy({ title, ask, easy, similar, lack, send }) {
  const pre = (p) => `p${p.id}-`, call = (x) => `「${esc(x.name)}」${x.prefecture ? `（${esc(x.prefecture)}）` : ''}`;
  /* 名稱相同的，預設使用既有的；只有來源網址相同的（例如同一篇文章介紹好幾個地方），預設另外新增 */
  const same = (p, found) => {
    const at = found.find((x) => norm(x.name) === norm(p.name));
    return `<p class="warn">「${title}」已經有${at ? '名稱' : '資料來源'}相同的${call(at || found[0])}${found.length > 1 ? `等 ${found.length} 筆` : ''}</p>
      <select name="${pre(p)}same" aria-label="${esc(p.name)}：要怎麼處理">${found.slice(0, 5).map((x) => `<option value="${x.id}"${x === at ? ' selected' : ''}>使用既有的${call(x)}，不另外新增</option>`).join('')}<option value="0"${at ? '' : ' selected'}>另外新增一筆</option></select>`;
  };
  const row = (p) => `<li data-id="${p.id}"><div class="row">${glyph(p)}<div class="grow"><b>${esc(p.name)}</b> <small>${esc(place(p))}</small></div><button type="button" class="icon" data-out aria-label="這次不新增 ${esc(p.name)}" title="這次不新增">×</button></div>
      <div class="same"${similar[p.id] ? '' : ' hidden'}>${similar[p.id] ? same(p, similar[p.id]) : ''}</div>${lack(p) ? `<div class="fields">${placeFields(true, pre(p))}</div>` : ''}</li>`;
  return openDialog({
    title: `新增至${title}`, submit: '新增', wide: true,
    body: `<p>${ask.length > 1 || easy.length ? `有 ${ask.length} 筆` : ''}需要${ask.some(lack) ? '補上地點' : ''}${ask.some(lack) && ask.some((p) => similar[p.id]) ? '，或' : ''}${ask.some((p) => similar[p.id]) ? '確認要不要重複新增' : ''}。${easy.length ? `其他 ${easy.length} 筆會一起新增。` : ''}</p><ul class="batch">${ask.map(row).join('')}</ul>`,
    onOpen(form, d) {
      const box = $('.batch', d), count = () => { const n = box.children.length + easy.length; $('footer .main', d).textContent = `新增 ${n} 筆`; $('footer .main', d).disabled = !n; };
      for (const p of ask.filter(lack)) bindPlaceFields(form, p, true, pre(p));
      box.addEventListener('click', (e) => { const b = e.target.closest('[data-out]'); if (b) { b.closest('li').remove(); count(); } });
      box.addEventListener('change', (e) => { if (e.target.name.endsWith('same')) { const f = $('.fields', e.target.closest('li')); if (f) f.hidden = +e.target.value > 0; } });      // 用既有的就不必補地點
      $$('.same select', box).forEach((x) => x.dispatchEvent(new Event('change', { bubbles: true })));
      count();
    },
    async onSubmit(form, d) {
      const rows = $$('.batch li', d), items = rows.map((li) => {
        const p = S.proposalById.get(+li.dataset.id), use = form[`${pre(p)}same`]?.value, at = lack(p) ? readPlace(form, pre(p)) : {};
        if (+use) return { id: p.id, use: +use };
        if (lack(p) && !PLACE.every((l) => at[l])) { li.scrollIntoView({ block: 'nearest' }); throw new Error(`「${p.name}」要選國家、地區、縣市，或按 × 這次不新增`); }
        return { id: p.id, ...at, ...(use ? { force: true } : {}) };
      });
      const made = await send([...items, ...easy]);
      if (!made.similar) return made;
      for (const [id, found] of Object.entries(made.similar)) {          // 補上地點之後才發現的相似資料
        const li = rows.find((x) => x.dataset.id === id), el = $('.same', li);
        el.innerHTML = same(S.proposalById.get(+id), found); el.hidden = false; li.parentElement.prepend(li);
        $('select', el).dispatchEvent(new Event('change', { bubbles: true }));
      }
      throw new Error(`有 ${Object.keys(made.similar).length} 筆已經有相似的資料，已排到最前面。請確認要怎麼處理，再按一次「新增」`);
    },
  });
}
async function unlink(p, kind) {
  const title = TO[kind][1];
  if (!await confirmBox('取消關聯', `<p>要取消「${esc(p.name)}」和「${title}」那一筆的關聯嗎？提案不會再標示「已新增至${title}」。</p><p class="hint">「${title}」裡的資料會保留，不需要的話請到那裡刪除。</p>`, '取消關聯', false)) return;
  await attempt(async () => { await api('DELETE', `proposals/${p.id}/${kind}`); await reloadAll(); toast('已取消關聯'); });
}
