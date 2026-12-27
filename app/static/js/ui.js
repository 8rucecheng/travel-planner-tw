/* 共用小工具：API、對話框、提示、表單 */
export const esc = window.TravelMap.esc;
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

export async function api(method, path, data) {
  const opt = { method, headers: { 'X-Travel-Planner': '1' } };
  if (data instanceof Blob) opt.body = data;
  else if (data !== undefined) { opt.body = JSON.stringify(data); opt.headers['Content-Type'] = 'application/json'; }
  let res;
  try { res = await fetch('/api/' + path, opt); } catch {
    throw new Error('連不到旅遊規劃工具，請重新執行「啟動旅遊規劃工具.bat」');
  }
  const out = await res.json();
  if (!res.ok && res.status !== 409) throw new Error(out.error || '發生錯誤');
  return out;
}

/* 儲存修改：只送出改過的欄位，附上原本的內容讓伺服器比對。AI 或其他視窗同時改了同一欄時，先問過再覆蓋。
   was 是打開表單時的資料，now 是表單的內容。回傳儲存後的資料；使用者決定不覆蓋時回傳 false */
const GROUPS = [['country', 'region', 'prefecture'], ['lat', 'lng', 'geo_level']];           // 要一起改才有意義的欄位
const plainText = (v) => (Array.isArray(v) ? v.map((x) => x.url ?? x).join('、') : String(v ?? '').trim());
const same = (a, b) => (Array.isArray(a) && Array.isArray(b) ? JSON.stringify(a) === JSON.stringify(b) : plainText(a) === plainText(b));
export async function saveChanges(path, was, now, back = '按「取消」會回到表單，你填的內容還在。') {
  const keys = new Set(Object.keys(now).filter((k) => !same(was[k], now[k])));
  for (const g of GROUPS) if (g.some((k) => keys.has(k))) g.forEach((k) => keys.add(k));
  if (!keys.size) return was;
  const only = (x) => Object.fromEntries([...keys].map((k) => [k, x[k] ?? null]));
  const r = await api('PUT', path, { ...only(now), base: only(was) });
  if (!r.conflict) return r;
  const c = r.conflict, row = (x) => `<dt>${esc(x.label)}</dt><dd><del>${esc(plainText(x.now) || '（空白）')}</del><ins>${esc(plainText(x.mine) || '（空白）')}</ins></dd>`;
  const go = await confirmBox('同樣的內容剛被改過', `<p>${c.by ? `<b>${esc(c.by)}</b> 在 ${esc(c.at.slice(5, 16).replace('-', '/'))} 改過` : '剛剛有人改過'}下面的內容。要換成你的嗎？</p>
    <dl class="clash">${c.fields.map(row).join('')}</dl><p class="hint">上面是目前的內容，下面是你的內容。${back}</p>`, '換成我的內容');
  return go ? api('PUT', path, only(now)) : false;
}

/* undo：給了就多一個「復原」按鈕，按下時執行。只有最近一次的動作可以復原 */
export function toast(text, bad = false, undo = null) {
  const el = document.createElement('div');
  el.className = 'toast' + (bad ? ' bad' : ''); el.textContent = text;
  if (undo) { $$('.toast button').forEach((x) => x.parentElement.remove()); const b = Object.assign(document.createElement('button'), { type: 'button', textContent: '復原' }); b.addEventListener('click', () => { el.remove(); undo(); }); el.append(b); }
  // 開著對話框時，提示要放進對話框裡才看得到（對話框在最上層）
  const open = $$('dialog[open]').pop();
  const host = open ? (open.querySelector('.toasts') || open.appendChild(Object.assign(document.createElement('div'), { className: 'toasts' }))) : $('#toasts');
  host.append(el);
  setTimeout(() => el.remove(), undo ? 10000 : bad ? 6000 : 2800);
}
/* 執行動作並把錯誤顯示出來；成功回傳 true */
export async function attempt(fn) {
  try { await fn(); return true; } catch (e) { toast(e.message, true); return false; }
}

/* 開啟對話框。onSubmit(form, dialog) 回傳 false 代表不要關閉；丟出錯誤會顯示在對話框裡。
   回傳 Promise：送出成功得到 onSubmit 的結果，取消得到 null。 */
export function openDialog({ title, body, submit = '儲存', cancel = '取消', wide = false, danger = false, onOpen, onSubmit }) {
  return new Promise((resolve) => {
    const d = document.createElement('dialog');
    d.className = wide ? 'wide' : '';
    d.innerHTML = `<form novalidate><header><h2>${esc(title)}</h2><button type="button" class="icon" data-close aria-label="關閉">×</button></header>
      <div class="body">${body}<p class="err" data-err hidden style="margin-top:14px"></p></div>
      <footer>${cancel ? `<button type="button" class="btn" data-close>${esc(cancel)}</button>` : ''}<button class="btn main ${danger ? 'danger' : ''}">${esc(submit)}</button></footer></form>`;
    document.body.append(d);
    let result = null;
    const form = $('form', d), err = $('[data-err]', d);
    d.addEventListener('close', () => { d.remove(); resolve(result); });
    $$('[data-close]', d).forEach((b) => b.addEventListener('click', () => d.close()));
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const btn = $('footer .main', d);
      err.hidden = true; btn.disabled = true;
      try {
        const r = onSubmit ? await onSubmit(form, d) : true;
        if (r !== false) { result = r ?? true; d.close(); }
      } catch (ex) { err.textContent = ex.message; err.hidden = false; err.scrollIntoView({ block: 'nearest' }); } finally { btn.disabled = false; }
    });
    d.showModal();
    if (onOpen) onOpen(form, d);
  });
}
export const confirmBox = (title, html, submit, danger = true) => openDialog({ title, body: html, submit, danger });

export const ADD = '__add__';
/* 下拉選單，最後一項是「＋ 新增…」 */
export function options(list, value, addText, emptyText) {
  const all = value && !list.includes(value) ? [...list, value] : list;
  return (emptyText !== undefined ? `<option value="">${esc(emptyText)}</option>` : '')
    + all.map((v) => `<option${v === value ? ' selected' : ''}>${esc(v)}</option>`).join('')
    + (addText ? `<option value="${ADD}">＋ ${esc(addText)}</option>` : '');
}
/* onAdd() 回傳 {value, text} 就加入選單並選取；回傳 null 則回到原本的選項 */
export function enableAdd(select, onAdd) {
  let last = select.value;
  select.addEventListener('change', async () => {
    if (select.value !== ADD) { last = select.value; return; }
    select.value = last;
    const made = await onAdd();
    if (!made) return;
    if (![...select.options].some((o) => o.value === String(made.value))) select.add(new Option(made.text, made.value), select.options.length - 1);
    select.value = last = String(made.value);
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
}
export const askName = (title, label) => openDialog({
  title, submit: '新增', body: `<div class="fields"><div class="f"><label for="nm">${esc(label)}</label><input id="nm" name="nm" type="text" maxlength="50"></div></div>`,
  onOpen: (f) => f.nm.focus(),
  onSubmit: (f) => { const v = f.nm.value.trim(); if (!v) throw new Error(`請輸入${label}`); return { value: v, text: v }; },
});

export const norm = (s) => String(s ?? '').normalize('NFKC').toLowerCase().replaceAll('臺', '台');
export function matcher(text) {
  const words = norm(text).split(/\s+/).filter(Boolean);
  return (hay) => words.every((w) => hay.includes(w));
}
export const debounce = (fn, ms = 160) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const WEEK = '日一二三四五六';
export function dayDate(start, day) {
  if (!start || !day) return '';
  const d = new Date(start + 'T00:00:00'); d.setDate(d.getDate() + day - 1);
  return `${d.getMonth() + 1}/${d.getDate()}（${WEEK[d.getDay()]}）`;
}
export function dateRange(p) {
  if (!p.start_date && !p.end_date) return '日期未定';
  const f = (s) => (s ? s.replaceAll('-', '/') : '未定');
  const n = tripDays(p);
  return `${f(p.start_date)} ～ ${f(p.end_date)}${n ? `（${n} 天）` : ''}`;
}
export const tripDays = (p) => (p.start_date && p.end_date ? Math.round((new Date(p.end_date) - new Date(p.start_date)) / 864e5) + 1 : 0);
/* 寬度剛好等於提示文字的搜尋框（data-ph 用來撐出寬度，樣式在 app.css 的 .search.fit） */
export const fitSearch = (placeholder, label, value = '') => `<div class="search fit" data-ph="${esc(placeholder)}">${SEARCH_ICON}<input type="search" id="q" size="1" placeholder="${esc(placeholder)}" aria-label="${esc(label)}" value="${esc(value)}"></div>`;
/* 查詢圖台的共同版面（旅遊資訊瀏覽、開啟後的旅遊規劃專案）：頂部是查詢條件，下方左側是結果列表、右側是地圖。
   top：標題；fields：查詢欄位；lead、tools：列表上方，筆數前面與最右邊的內容；before／after：列表的前後。手機上查詢條件與列表輪流顯示 */
export function drawPanel({ title, top, fields, lead = '', tools = '', before = '', list = '<ul class="list" id="list"></ul>', after = '' }) {
  const el = $('#panel');
  el.classList.remove('asking');
  el.innerHTML = `<div class="query" role="search" aria-label="查詢條件">${top}${fields}<button type="button" class="btn main narrow" data-fold>看結果</button></div>
    <div class="results"><div class="row rhead narrow"><b class="grow" id="rtitle">${esc(title)}</b><button type="button" class="btn small" data-fold>查詢條件</button></div>
      ${before}<div class="bar">${lead}<b id="n" aria-live="polite"></b><button type="button" class="link" id="reset" hidden>清除篩選</button><span class="grow"></span>${tools}</div>${list}${after}</div>`;
  $$('[data-fold]', el).forEach((b) => b.addEventListener('click', () => el.classList.toggle('asking')));
}
/* 結果筆數，以及有沒有套用條件（決定「清除篩選」要不要出現） */
export function drawCount(text, active) {
  $('#n').textContent = text;
  $('#reset').hidden = !active;
  const [see, ask] = $$('#panel [data-fold]');
  see.textContent = `看結果（${text}）`; ask.textContent = active ? '查詢條件（使用中）' : '查詢條件';
}

/* 卡片頁面（旅遊tips、旅遊成員提案、專案清單）的查詢條件（.qhead）：往下捲動時固定在頂部。手機寬度只固定搜尋框，其他條件按「查詢條件」才展開。
   回傳「改了條件」要呼叫的函式：重畫清單，並從第一筆開始看 */
export function bindHead(render) {
  const page = $('#page'), head = $('.qhead', page), list = $('.tips', page), fold = $('[data-fold]', head);
  fold?.addEventListener('click', () => { fold.textContent = head.classList.toggle('asking') ? '收起條件' : '查詢條件'; });
  return () => {
    const top = head.previousElementSibling.getBoundingClientRect().bottom - page.getBoundingClientRect().top + page.scrollTop, stuck = page.scrollTop > top - 2;          // 捲動位置可能差不到 1 像素
    list.style.minHeight = stuck ? `${page.clientHeight - head.offsetHeight}px` : '';      // 結果變少時，固定在頂部的條件才不會跟著移動
    render();
    if (stuck) page.scrollTop = top;
  };
}

export const SEARCH_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>';
export async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast('已複製'); } catch { toast('無法自動複製，請手動選取文字', true); }
}
/* 畫面上 data- 屬性裡的代號：數字是 ID，p 加數字是提案 */
export const toKey = (t) => (/^\d+$/.test(t) ? +t : t);
