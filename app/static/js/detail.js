/* 旅遊資訊的內容面板、編輯表單、資料來源、加入專案（「旅遊資訊瀏覽」與「旅遊規劃」共用；編輯表單「旅遊成員提案」也會用到） */
import { $, $$, api, attempt, confirmBox, copy, dateRange, dayDate, esc, norm, openDialog, saveChanges, toast, tripDays } from './ui.js';
import { S, atlas, focusOn, pickPoint, refresh as reloadAll, tipOf } from './main.js';
import * as explore from './explore.js';
import * as plan from './plan.js';
import * as proposals from './proposals.js';
import { bindPlaceFields, bindTags, memberTag, placeFields, readPlace, readTags, tagField, tagLabels } from './options.js';

const TM = window.TravelMap;
let current_ = null, lastProject = '';
export const current = () => current_;

/* key：旅遊資訊的 ID；在專案裡也可以是提案（p 加 ID） */
export function open(key, { fly = true } = {}) {
  const s = S.byKey.get(key);
  if (!s) return close();
  const fresh = current_ !== key;
  current_ = key;
  draw(s, fresh);
  atlas.spots.select(key);
  (S.view === 'plan' ? plan : explore).mark(key);
  if (fly && fresh && s.lat != null) focusOn(s.lat, s.lng, s.geo_level === '精確' ? 11 : 9);
}
export function close() {
  if (current_ == null) return;
  current_ = null;
  $('#detail').hidden = true; $('#detail').innerHTML = '';
  atlas.spots.select(null); explore.mark(null); plan.mark(null);
}
export function refresh() {
  if (current_ == null) return;
  const s = S.byKey.get(current_), memo = $('#d-memo'), typing = memo && memo === document.activeElement;
  if (s && typing && memo.value !== memo.defaultValue) return;      // 行程備註打到一半，等存好再更新
  s ? draw(s, false) : close();
  if (typing) $('#d-memo')?.focus({ preventScroll: true });
}
/* 建立者與最後更新的人 */
export const credit = (x) => `<p class="hint byline">${x.created_by ? `建立者 ${esc(x.created_by)}・` : ''}最後更新 ${esc(x.updated_at.slice(0, 16).replaceAll('-', '/'))}（${esc(x.updated_by)}）</p>`;

export const sourceLink = (x, name) => {
  const local = x.url.startsWith('/sources/');
  const url = local ? `${x.url}#:~:text=${encodeURIComponent(name)}` : x.url;
  return `<li><a href="${esc(url)}" target="_blank" rel="noopener noreferrer"><span>${esc(x.title)}</span><small>${local ? '離線可看' : '需要網路 ↗'}</small></a></li>`;
};

function draw(s, fresh) {
  const el = $('#detail'), top = fresh ? 0 : $('.dbody', el)?.scrollTop || 0, project = S.projectId && S.projects.find((p) => p.id === S.projectId);
  const item = project?.items.find((i) => i.key === s.key), own = s.kind === 'proposals';
  const near = s.lat != null ? atlas.nearestStations(s.lat, s.lng) : [];
  const days = item ? Math.max(tripDays(project), ...project.items.map((i) => i.day || 0), 0) + 1 : 0;
  el.innerHTML = `<div class="dhead"><div class="row between"><div class="row" style="flex-wrap:wrap">${own ? `${proposals.glyph(s)}<a class="tag got" href="#proposals/${s.id}">旅遊成員提案</a>${s.members.map(memberTag).join('')}` : explore.glyph(s)}${tagLabels(s).join('')}</div><button class="icon" data-a="close" aria-label="關閉內容">×</button></div>
      <h2 style="margin-top:6px">${esc(s.name)}</h2>${s.name_local && s.name_local !== s.name ? `<p class="local">${esc(s.name_local)}</p>` : ''}
      <p class="meta" style="color:var(--soft)">${esc(explore.place(s))}</p></div>
    <div class="dbody">
      ${item ? `<section><h3>行程安排</h3><div class="fields"><div class="f"><label for="d-day">第幾天</label><select id="d-day"><option value="">未排日期</option>${Array.from({ length: days }, (_, i) => `<option value="${i + 1}"${item.day === i + 1 ? ' selected' : ''}>第 ${i + 1} 天 ${dayDate(project.start_date, i + 1)}</option>`).join('')}</select></div>
        <div class="f"><span class="lab">當天順序</span><div class="row"><button class="btn small" data-a="up">上移</button><button class="btn small" data-a="down">下移</button></div></div>
        <div class="f"><label for="d-memo">行程備註</label><textarea id="d-memo" style="min-height:62px" placeholder="例：10:00 抵達、需先訂票">${esc(item.memo)}</textarea></div></div></section>` : ''}
      ${s.note ? `<section><h3>說明</h3><p>${esc(s.note)}</p></section>` : ''}
      ${s.memo ? `<section><h3>備註</h3><p>${esc(s.memo)}</p></section>` : ''}
      <section><h3>資料來源</h3>${s.sources.length ? `<ul class="src">${s.sources.map((x) => sourceLink(x, s.name)).join('')}</ul>` : '<p class="hint">沒有資料來源</p>'}</section>
      <section><h3>位置</h3>${s.lat == null ? '<p>尚未定位，不會顯示在地圖上。按「編輯」可以在地圖上點選位置。</p>' : `<dl class="kv"><dt>定位</dt><dd>${s.geo_level === '概略' ? '<b>概略位置</b>' : '精確'}${s.geo_note ? `（${esc(s.geo_note)}）` : ''}</dd>
        <dt>座標</dt><dd>${s.lat}, ${s.lng} <button class="link" data-a="copy">複製</button></dd>
        ${near.length ? `<dt>最近車站</dt><dd>${near.map((n) => `${esc(n.name)}（${esc(n.lines[0])}）直線 ${TM.km(n.d)}`).join('<br>')}</dd>` : ''}
        <dt>線上地圖</dt><dd><a href="https://www.google.com/maps/search/?api=1&query=${s.geo_level === '精確' ? `${s.lat},${s.lng}` : encodeURIComponent(s.name_local || s.name)}" target="_blank" rel="noopener noreferrer">Google 地圖 ↗</a>（需要網路）</dd></dl>`}</section>
      ${s.projects.length && !item ? `<section><h3>已加入的旅遊規劃專案</h3>${s.projects.map((p) => `<a href="#plan/${p.id}">${esc(p.name)}</a>`).join('、')}</section>` : ''}
      <section>${credit(s)}<details id="log"><summary>更新紀錄</summary><ul class="log"></ul></details></section>
    </div>
    <div class="dfoot"><button class="btn" data-a="edit">編輯</button>${item ? '<button class="btn danger" data-a="remove">移出專案</button>' : '<button class="btn main" data-a="join">加入專案</button><button class="btn danger" data-a="delete">刪除</button>'}</div>`;
  el.hidden = false;
  $('.dbody', el).scrollTop = top;
  $$('[data-a]', el).forEach((b) => b.addEventListener('click', () => actions[b.dataset.a](s, project, b)));
  $('#log', el).addEventListener('toggle', (e) => { if (e.target.open) loadLog(`${s.kind}/${s.id}`, $('#log ul')); }, { once: true });
  const save = (data) => attempt(async () => { if ('memo' in data) $('#d-memo', el).defaultValue = data.memo; const r = await saveChanges(`projects/${project.id}/${s.kind}/${s.id}`, item, data, '按「取消」會保留目前的內容。'); await reloadAll(); if (r) toast('已儲存行程'); });
  $('#d-day', el)?.addEventListener('change', (e) => save({ day: e.target.value }));
  $('#d-memo', el)?.addEventListener('change', (e) => save({ memo: e.target.value }));
}

export const NAME = { spots: '旅遊資訊瀏覽', tips: '旅遊tips', proposals: '旅遊成員提案' };
const actions = {
  close,
  edit: (s) => (s.kind === 'proposals' ? proposals.edit(s) : edit(s)),
  copy: (s) => copy(`${s.lat}, ${s.lng}`),
  join: (s, p, b) => addMenu(b, [s.id], s.kind),
  up: (s, p) => plan.shift(p, s.key, -1),
  down: (s, p) => plan.shift(p, s.key, 1),
  remove: (s, p) => plan.takeOut(p, [s.key]),
  async delete(s) {
    if (s.kind === 'proposals') return proposals.remove(s);
    const used = s.projects.length ? `<p class="warn" style="margin-top:10px">這筆資料也會從 ${s.projects.length} 個旅遊規劃專案中移除：${s.projects.map((p) => esc(p.name)).join('、')}</p>` : '';
    if (!await confirmBox('刪除旅遊資訊', `<p>要刪除「${esc(s.name)}」嗎？刪除後無法在畫面上復原。</p>${used}`, '刪除')) return;
    await attempt(async () => { await api('DELETE', `spots/${s.id}`); close(); await reloadAll(); toast('已刪除'); });
  },
};

export const FIELD = { name: '名稱', name_local: '原文名稱', country: '國家', region: '地區', prefecture: '縣市', type: '類型', note: '說明', memo: '備註', lat: '緯度', lng: '經度', geo_level: '定位精度', geo_note: '定位說明', tags: '標籤', tip_tags: '旅遊tips標籤', members: '旅遊成員', sources: '資料來源', title: '標題', category: '分類', content: '內容' };
export const plain = (v) => (v == null || v === '' ? '（空白）' : Array.isArray(v) ? v.map((x) => x.url ? `${x.title} ${x.url}` : x).join('、') || '（空白）' : v);
/* 修改前後的內容。新增的只有後面，移除的只有前面 */
const without = (list, other) => { const has = new Set(other.map((x) => x.url || x)), left = list.filter((x) => !has.has(x.url || x)); return left.length ? left : null; };
function lessOf(k, a, b) {                   // 標籤與資料來源只列出有增減的，沒有增減（只改順序或標題）才列出全部
  if (!['tags', 'tip_tags', 'members', 'sources'].includes(k) || !Array.isArray(a) || !Array.isArray(b)) return [a, b];
  const out = [without(a, b), without(b, a)];
  return out[0] || out[1] ? out : [a, b];
}
const text = (k, v) => `${k === '顏色' && v[0] === '#' ? `<i class="dot" style="--c:${esc(v)}"></i>` : ''}${esc(plain(v))}`;
export const changed = (list) => Object.entries(list).map(([k, v]) => [k, lessOf(k, ...v)]).map(([k, [a, b]]) => `<div class="diff"><b>${esc(FIELD[k] || k)}</b>　${a == null ? '' : `<del>${text(k, a)}</del>`}${a != null && b != null ? ' → ' : ''}${b == null ? '' : `<ins>${text(k, b)}</ins>`}</div>`).join('');
/* path：spots/編號、tips/編號 或 proposals/編號 */
export async function loadLog(path, ul) {
  await attempt(async () => {
    const { changes } = await api('GET', `${path}/changes`);
    ul.innerHTML = changes.map((c) => `<li><b>${esc(c.at.slice(0, 16))}</b> ${esc(c.by)} ${esc(c.action)}${changed(c.detail)}</li>`).join('') || '<li>沒有紀錄</li>';
  });
}

/* ---------- 編輯／新增 ---------- */
/* 資料來源欄位，旅遊tips 的表單也用同一套 */
const srcRow = (x = { title: '', url: '' }) => `<div class="srcrow"><input type="text" name="st" placeholder="標題" aria-label="來源標題" value="${esc(x.title)}"><input type="text" name="su" placeholder="https://" aria-label="來源網址" value="${esc(x.url)}"><button type="button" class="icon" data-rm aria-label="移除這個來源">×</button></div>`;
export const sourceFields = (list) => `<div class="f"><span class="lab">資料來源</span><div id="srcs">${(list.length ? list : [undefined]).map(srcRow).join('')}</div><div><button type="button" class="btn small" data-add>＋ 新增來源</button></div></div>`;
export function bindSources(d) {
  $('[data-add]', d).addEventListener('click', () => { $('#srcs', d).insertAdjacentHTML('beforeend', srcRow()); $('#srcs .srcrow:last-child input', d).focus(); });
  $('#srcs', d).addEventListener('click', (e) => { if (e.target.closest('[data-rm]')) e.target.closest('.srcrow').remove(); });
}
export const readSources = (form) => $$('.srcrow', form).map((r) => ({ title: $('[name=st]', r).value, url: $('[name=su]', r).value })).filter((x) => x.title.trim() || x.url.trim());

/* 旅遊資訊和旅遊成員提案的欄位幾乎相同，共用一份表單。每種資料不同的地方：
   path API 路徑；title 名稱；must 國家、地區、縣市是否必填；tags [[標籤種類, 欄位, 引用時的名稱]]；
   similar(相似的資料, 表單內容) 已經有相似的資料時怎麼做；done(儲存後的資料, 是否新增) */
const SPOT = {
  path: 'spots', title: '旅遊資訊', must: true, tags: [['spots', 'tags']],
  async similar(list, data) {
    const go = await confirmBox('可能重複', `<p>已經有相似的旅遊資訊：</p><ul style="padding-left:22px">${list.map((x) => `<li>${esc(x.name)}（${esc(x.prefecture)}）</li>`).join('')}</ul>`, '仍要新增', false);
    return go ? api('POST', 'spots', { ...data, force: true }) : false;
  },
  done: (saved, isNew) => open(saved.id, { fly: isNew }),
};
export async function edit(s, draft, k = SPOT) {
  const v = draft || s || { name: '', name_local: '', country: k.must ? '日本' : '', region: '', prefecture: '', note: '', memo: '', lat: null, lng: null, geo_level: '', geo_note: '', ...Object.fromEntries(k.tags.map(([, f]) => [f, []])), sources: [] };
  const text = (id, label, cls, val, extra = '') => `<div class="f ${cls}"><label for="e-${id}">${label}</label><input type="text" id="e-${id}" name="${id}" value="${esc(val ?? '')}" ${extra}></div>`;
  let picking = null;
  const values = (form) => ({
    name: form.name.value, name_local: form.name_local.value, ...readPlace(form),
    note: form.note.value, memo: form.memo.value, lat: form.lat.value.trim(), lng: form.lng.value.trim(), geo_level: form.geo_level.value, geo_note: form.geo_note.value,
    ...Object.fromEntries(k.tags.map(([kind, f]) => [f, readTags(form, kind)])), sources: readSources(form),
  });
  const saved = await openDialog({
    title: `${s ? '編輯' : '新增'}${k.title}`, wide: true,
    body: `<div class="fields">${text('name', '名稱（必填）', 'h', v.name, 'maxlength="200" required')}${text('name_local', '原文名稱', 'h', v.name_local, 'placeholder="例：河口湖"')}
      ${k.tags.map(([kind, f, label]) => tagField(kind, v[f], label)).join('')}
      ${placeFields(k.must)}
      <div class="f"><label for="e-note">說明</label><textarea id="e-note" name="note">${esc(v.note)}</textarea></div>
      <div class="f"><label for="e-memo">備註</label><textarea id="e-memo" name="memo" style="min-height:58px" placeholder="自己的筆記">${esc(v.memo)}</textarea></div>
      ${text('lat', '緯度', 't', v.lat, 'inputmode="decimal" placeholder="35.5170"')}${text('lng', '經度', 't', v.lng, 'inputmode="decimal" placeholder="138.7500"')}
      <div class="f t"><span class="lab">&nbsp;</span><button type="button" class="btn" data-pick>在地圖上點選</button></div>
      <div class="f t"><label for="e-level">定位精度</label><select id="e-level" name="geo_level"><option value="精確"${v.geo_level === '精確' ? ' selected' : ''}>精確</option><option value="概略"${v.geo_level === '概略' ? ' selected' : ''}>概略（代表位置）</option></select></div>
      <div class="f" style="grid-column:span 4"><label for="e-geo">定位說明</label><input type="text" id="e-geo" name="geo_note" value="${esc(v.geo_note)}" placeholder="例：以第一個景點為代表位置"></div>
      ${sourceFields(v.sources)}</div>`,
    onOpen(form, d) {
      bindPlaceFields(form, v, k.must); for (const [kind, f] of k.tags) bindTags(d, kind, v[f]);
      bindSources(d);
      $('[data-pick]', d).addEventListener('click', () => { picking = values(form); d.close(); });
      if (!s) form.name.focus();
    },
    async onSubmit(form) {
      const data = values(form);
      if (s) return saveChanges(`${k.path}/${s.id}`, s, data);
      const r = await api('POST', k.path, data);
      return r.similar ? k.similar(r.similar, data) : r;
    },
  });
  if (picking) {          // 暫時收起表單，到地圖上點一下，再帶著原本填的內容回來
    const p = await pickPoint(picking);
    return edit(s, { ...picking, ...(p || {}) }, k);
  }
  if (!saved) return;
  await attempt(async () => { await reloadAll(); toast('已儲存'); k.done(saved, !s); });
}

/* ---------- 專案表單、加入專案 ---------- */
export function projectForm(p) {
  return openDialog({
    title: p ? '編輯旅遊規劃專案' : '新增旅遊規劃專案',
    body: `<div class="fields"><div class="f"><label for="p-name">專案名稱（必填）</label><input id="p-name" name="pname" type="text" maxlength="100" value="${esc(p?.name)}" placeholder="例：2027 春 九州自駕"></div>
      <div class="f h"><label for="p-s">開始日期</label><input id="p-s" name="start" type="date" value="${esc(p?.start_date)}"></div><div class="f h"><label for="p-e">結束日期</label><input id="p-e" name="end" type="date" value="${esc(p?.end_date)}"></div>
      <div class="f"><label for="p-note">說明</label><textarea id="p-note" name="note">${esc(p?.note)}</textarea></div></div>`,
    onOpen: (f) => f.pname.focus(),
    async onSubmit(f) {
      const data = { name: f.pname.value.trim(), start_date: f.start.value, end_date: f.end.value, note: f.note.value };
      if (p) return await saveChanges(`projects/${p.id}`, p, data) && { value: p.id, text: data.name };
      return { value: (await api('POST', 'projects', data)).id, text: data.name };
    },
  });
}

/* 「加入專案」「加入到…」的選單：在按鈕旁邊打開，點一下就加入，不必再確認；加錯了可以按提示裡的「復原」。勾選的多筆、內容面板和檢視視窗共用。
   kind：加入的是旅遊資訊、旅遊tips 或提案。提案還可以複製到「旅遊資訊瀏覽」「旅遊tips」。done：加入後要做的事 */
export function addMenu(btn, ids, kind, done = () => {}) {
  if (performance.now() - (btn.shut || 0) < 250) return;                 // 選單開著時再按一次按鈕，是要關閉
  const own = kind === 'proposals', unit = kind === 'tips' ? '則' : '筆', title = (x) => x.name ?? x.title;
  const list = ids.map((id) => ({ spots: S.byId, tips: S.tipById, proposals: S.proposalById }[kind].get(id))).filter(Boolean);
  const inside = (p, x) => (kind !== 'tips' && p.items.some((i) => i.key === x.key)) || (kind !== 'spots' && p.tips.includes(x.key));
  const asTip = (x) => kind === 'tips' || (own && !x.tags.length && x.tip_tags.length && x.lat == null);      // 放在專案的旅遊tips，不排進行程：沒有位置、只有 tips 標籤的提案也是
  // 提案和它複製出去的那一筆（或名稱相同的）可能都放進同一個專案，先提醒
  const linked = (a, b) => a.kind === 'proposals' && b.kind !== 'proposals' && (a[b.kind === 'spots' ? 'spot_id' : 'tip_id'] === b.id || norm(title(a)) === norm(title(b)));
  const twins = (p) => [...p.items.map((i) => S.byKey.get(i.key)), ...p.tips.map(tipOf)].filter((b) => b && list.some((a) => linked(a, b) || linked(b, a)));
  const full = (p) => list.every((x) => inside(p, x));
  const row = (p) => {
    const old = list.filter((x) => inside(p, x)).length, all = full(p), same = all ? [] : twins(p), n = all || kind === 'tips' ? 0 : Math.max(tripDays(p), ...p.items.map((i) => i.day || 0), 0);
    const chips = Array.from({ length: n }, (_, i) => `<button type="button" data-to data-day="${i + 1}" title="第 ${i + 1} 天 ${dayDate(p.start_date, i + 1)}" aria-label="加入「${esc(p.name)}」第 ${i + 1} 天">${i + 1}</button>`).join('') + (own && !all ? `<button type="button" data-to data-tip aria-label="加入「${esc(p.name)}」的旅遊tips">放在旅遊tips</button>` : '');
    return `<li data-project="${p.id}"><button type="button" class="to" data-to${all ? ' disabled' : ''}><b>${esc(p.name)}</b><small>${all ? '已經在這個專案裡' : `${dateRange(p)}${old ? `・有 ${old} ${unit}已經在裡面，會略過` : ''}`}</small>${same.length ? `<small class="twin">已經有同一個地方：${same.slice(0, 3).map((x) => `「${esc(title(x))}」（${NAME[x.kind]}）`).join('、')}${same.length > 3 ? `等 ${same.length} 筆` : ''}，再加入會出現兩筆</small>` : ''}</button>${chips ? `<div class="days">${n ? '<span>第幾天</span>' : ''}${chips}</div>` : ''}</li>`;
  };
  const copyRow = ([k, [col, name]]) => { const old = list.filter((p) => p[col]).length; return `<li><button type="button" class="to" data-copy="${k}"${old === list.length ? ' disabled' : ''}><b>${name}</b>${old ? `<small>${old === list.length ? '已經新增過' : `有 ${old} 筆已經新增過，會略過`}</small>` : ''}</button></li>`; };
  const pop = Object.assign(document.createElement('div'), { className: 'mselpop addpop', popover: 'auto' });
  pop.innerHTML = `${own ? '<h4>加入專案</h4>' : ''}<ul>${[...S.projects].sort((a, b) => full(a) - full(b) || (b.id === lastProject) - (a.id === lastProject)).map(row).join('')}<li><button type="button" class="to link" data-new>＋ 新增專案…</button></li></ul>${own ? `<h4>複製一份到（提案會保留）</h4><ul>${Object.entries(proposals.TO).map(copyRow).join('')}</ul>` : ''}`;

  async function put(id, day, tip) {
    const p = S.projects.find((x) => x.id === id); if (!p) return;
    const fresh = list.filter((x) => !inside(p, x)), tips = fresh.filter((x) => tip || (!day && asTip(x))), items = fresh.filter((x) => !tips.includes(x)), n = fresh.length;
    const ok = await attempt(async () => {
      for (const [part, as_tip] of [[items, false], [tips, true]]) if (part.length) await api('POST', `projects/${id}/${kind}`, { [{ spots: 'spot_ids', tips: 'tip_ids', proposals: 'proposal_ids' }[kind]]: part.map((x) => x.id), day, as_tip });
      await reloadAll();
    });
    if (!ok) return;
    lastProject = id; done();
    toast(`已把${n > 1 ? ` ${n} ${unit}` : `「${title(fresh[0])}」`}加入「${p.name}」${day ? `第 ${day} 天` : tip ? '的旅遊tips' : ''}${items.length && tips.length ? `（其中 ${tips.length} 筆沒有位置，放在旅遊tips）` : ''}`, false,
      () => attempt(async () => { await api('POST', `projects/${id}/remove`, { [kind === 'tips' ? 'tips' : 'items']: fresh.map((x) => x.key) }); await reloadAll(); toast('已復原'); }));
  }
  pop.addEventListener('click', async (e) => {
    const b = e.target.closest('button'); if (!b) return;
    pop.hidePopover();
    if (b.dataset.copy) return proposals.copyMany(ids, b.dataset.copy, done);
    if ('to' in b.dataset) return put(+b.closest('li').dataset.project, +b.dataset.day || null, 'tip' in b.dataset);
    const made = await projectForm(null);
    if (made && await attempt(reloadAll)) await put(made.value, null, false);
  });
  pop.addEventListener('beforetoggle', (e) => { if (e.newState === 'closed') btn.shut = performance.now(); });
  pop.addEventListener('toggle', (e) => { if (e.newState === 'closed') pop.remove(); });
  (btn.closest('dialog') || document.body).append(pop);                 // 視窗開著時，選單要放在視窗裡才能點
  pop.showPopover();
  const r = btn.getBoundingClientRect(), w = Math.min(370, innerWidth - 16), up = r.top > innerHeight - r.bottom;
  Object.assign(pop.style, { width: `${w}px`, left: `${Math.min(Math.max(8, r.right - w), innerWidth - w - 8)}px`, maxHeight: `${(up ? r.top : innerHeight - r.bottom) - 14}px`, top: up ? 'auto' : `${r.bottom + 6}px`, bottom: up ? `${innerHeight - r.top + 6}px` : 'auto' });
  $('button:not(:disabled)', pop).focus({ preventScroll: true });
}
