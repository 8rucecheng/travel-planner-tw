/* 一次處理多筆：「旅遊資訊瀏覽」「旅遊tips」「旅遊成員提案」與開啟的旅遊規劃專案共用。每一筆前面都有勾選框，勾了就出現操作列，全部取消就收起來，不必切換模式。
   換了查詢條件，已經勾選的仍會保留 */
import { $, $$, esc } from './ui.js';

export const ALL = '<label class="check"><input type="checkbox" data-every>全選</label>';
export const BAR = '<div class="actbar" role="group" aria-label="勾選的項目" hidden></div>';
const KEY = '[data-pick], [data-id]', keyOf = (el) => el.dataset.pick ?? el.dataset.id;
/* root：頁面（#panel 或 #page），裡面要有 ALL、BAR，每個項目用 data-id 或 data-pick 標示 ID；unit：單位；label：按鈕名稱；danger：按鈕是移除類的動作；
   get：這個 ID 還在嗎；shown：目前的清單 [{ id }]，「全選」就是勾選這些；go(按鈕, 勾選的 ID, 取消勾選)：按下按鈕要做的事；start：一開始就勾選的 ID；text：已選幾筆的寫法。ID 一律是文字 */
export function multi({ root, unit = '筆', label, danger = false, get, shown, go, start = [], text = (ids) => `<b>${ids.length}</b> ${unit}` }) {
  const page = $(root), every = $('[data-every]', page), bar = $('.actbar', page), picked = new Set(start);
  let last = null;            // 上一次勾選的，按住 Shift 時從它一路勾到這一筆
  bar.innerHTML = `<button type="button" class="icon" data-none aria-label="取消勾選" title="取消勾選">×</button><span class="grow" aria-live="polite"></span><button type="button" class="btn main${danger ? ' danger' : ''}" data-go>${label}</button>`;
  const ids = () => shown().map((x) => String(x.id));
  function paint() {
    $$('.pick', page).forEach((x) => { const el = x.closest(KEY), on = picked.has(keyOf(el)); el.classList.toggle('picked', on); $('input', x).checked = on; });
    m.draw();
  }
  const clear = () => { picked.clear(); last = null; paint(); };
  const m = {
    ids: () => [...picked],
    check: (x) => `<label class="pick"><input type="checkbox" aria-label="勾選 ${esc(x.name ?? x.title)}"${picked.has(String(x.id)) ? ' checked' : ''}></label>`,
    cls: (x) => (picked.has(String(x.id)) ? ' picked' : ''),
    /* 點了清單：點到勾選框就處理並回傳 true，其他地方回傳 false */
    click(e) {
      if (!e.target.closest('.pick')) return false;
      if (e.target.tagName !== 'INPUT') return true;              // 點到勾選框的外圍時，瀏覽器會接著觸發勾選框本身
      const id = keyOf(e.target.closest(KEY)), on = e.target.checked, list = ids(), a = list.indexOf(last), b = list.indexOf(id);
      for (const x of e.shiftKey && a >= 0 ? list.slice(Math.min(a, b), Math.max(a, b) + 1) : [id]) on ? picked.add(x) : picked.delete(x);
      last = id;
      paint();
      return true;
    },
    draw() {
      for (const id of picked) if (!get(id)) picked.delete(id);          // 已經被刪除的
      const list = ids(), here = list.filter((id) => picked.has(id)).length, away = picked.size - here;
      every.checked = !!here && here === list.length; every.indeterminate = !!picked.size && !every.checked; every.disabled = !list.length;
      bar.hidden = !picked.size; bar.parentElement.classList.toggle('multi', !!picked.size);
      $('.grow', bar).innerHTML = `已選 ${text([...picked])}${away ? `（${away} ${unit}不在目前的清單）` : ''}`;
    },
  };
  every.addEventListener('change', () => { for (const id of ids()) every.checked ? picked.add(id) : picked.delete(id); paint(); });
  $('[data-none]', bar).addEventListener('click', clear);
  $('[data-go]', bar).addEventListener('click', (e) => go(e.currentTarget, [...picked], clear));
  return m;
}
