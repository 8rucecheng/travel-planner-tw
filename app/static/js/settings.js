/* 設定的頁籤：備份與連線（匯出備份、匯入、AI 連線）、異動紀錄、標籤管理、共用選項管理 */
import { $, $$, SEARCH_ICON, api, attempt, confirmBox, copy, esc, matcher, norm, toast } from './ui.js';
import { S, reload } from './main.js';
import { logView } from './log.js';
import { KIND, LABEL, PLACE, children, mergeTag, noun, path, placeDialog, placeUse, removePlace, removeTag, tagDialog, tagGlyph, tagUse } from './options.js';

let file = null, checked = null, tab = 'backup', part = null;       // part：異動紀錄頁籤的 { refresh }
const TABS = [['backup', '備份與 AI 連線'], ['log', '異動紀錄'], ['tags', '標籤管理'], ['options', '共用選項管理']];
const frame = (html) => { $('#page').innerHTML = `<div class="setpage"><h1>設定</h1><nav class="tabs" aria-label="設定頁籤">${TABS.map(([k, t]) => `<a href="#settings${k === 'backup' ? '' : '/' + k}"${k === tab ? ' aria-current="page"' : ''}>${t}</a>`).join('')}</nav>${html}</div>`; };

export async function show(id) {
  tab = TABS.some(([k]) => k === id) ? id : 'backup';
  file = checked = part = null;
  if (tab === 'log') {
    frame(`<form class="row me" id="me"><label for="me-n">你的名字</label><input type="text" id="me-n" name="nm" maxlength="20" placeholder="使用者" value="${esc(S.me.name === '使用者' ? '' : S.me.name)}"><button class="btn">儲存</button><span class="hint">你在這台電腦做的修改，會用這個名字記錄；AI 做的修改會記為「AI」</span></form><div id="part"></div>`);
    $('#me').addEventListener('submit', (e) => { e.preventDefault(); attempt(async () => { await api('PUT', 'me', { name: e.target.nm.value }); await reload(); toast('已儲存名字'); }); });
    part = logView($('#part'));
    return;
  }
  if (tab !== 'backup') return showManage();
  await showBackup();
}

/* ---------- 標籤管理、共用選項管理 ---------- */
const HINT = { country: '最上層，底下可以有多個地區', region: '每個地區關聯一個國家', prefecture: '每個縣市關聯一個地區', spots: '每筆旅遊資訊可以有多個標籤。按「編輯」可以改名稱和顏色', tips: '每則 tips 可以有多個標籤。按「編輯」可以改名稱和顏色', members: '管理標籤「旅遊成員」，記錄提案是誰提的。按「編輯」可以改名字和顏色' };
const pick = { country: '', region: '' };        // 地區、縣市清單目前篩選的上一層（選項 ID）
const boxes = () => (tab === 'tags' ? Object.keys(KIND) : PLACE), titleOf = (key) => KIND[key] || LABEL[key];
const upName = (p) => PLACE.slice(0, PLACE.indexOf(p.level)).map((l) => path(p)[l]).join('／');
const used = (n) => (n ? `使用中 ${n} 筆` : '尚未使用');

/* 區塊的外框只畫一次，之後只更新清單，搜尋時輸入框才不會失去焦點 */
function showManage() {
  pick.country = pick.region = '';
  const above = { region: 'country', prefecture: 'region' };
  frame(`<div class="mcols" id="manage">${boxes().map((k) => `<div class="mbox" data-box="${k}"><div class="mhead"><div class="row"><h2 class="grow">${titleOf(k)}（<span data-n></span>）</h2><button type="button" class="btn small main" data-do="add" aria-label="新增${titleOf(k)}">＋ 新增</button></div><p class="hint">${HINT[k]}</p>
    <div class="search">${SEARCH_ICON}<input type="search" data-q placeholder="搜尋${tab === 'tags' ? noun(k) : titleOf(k)}…" aria-label="搜尋${titleOf(k)}${tab === 'tags' ? `的${noun(k)}` : ''}"></div>${above[k] ? `<select data-pick="${above[k]}" aria-label="只看某個${LABEL[above[k]]}"></select>` : ''}</div><ul class="mlist"></ul></div>`).join('')}</div>`);
  const el = $('#manage');
  el.addEventListener('input', (e) => { if (e.target.matches('[data-q]')) drawManage(); });
  el.addEventListener('change', (e) => { const l = e.target.dataset.pick; if (l) { pick[l] = +e.target.value || ''; drawManage(); } });
  el.addEventListener('click', (e) => {
    const b = e.target.closest('[data-do]'); if (!b) return;
    const key = b.closest('.mbox').dataset.box, id = +b.closest('li')?.dataset.id, act = b.dataset.do;
    if (tab === 'tags') {
      const t = S.tags[key].find((x) => x.id === id);
      return ({ add: tagDialog, edit: tagDialog, merge: mergeTag, del: removeTag })[act](key, t);
    }
    const p = S.places.find((x) => x.id === id);
    if (act === 'del') return removePlace(p);
    return placeDialog(key, p, key === 'region' ? pick.country : pick.region);
  });
  drawManage();
}

function drawManage() {
  const has = (id, level) => S.places.some((p) => p.id === id && p.level === level);
  if (!has(pick.country, 'country')) pick.country = '';
  if (!has(pick.region, 'region') || (pick.country && !children('region', pick.country).some((r) => r.id === pick.region))) pick.region = '';
  const country = (p) => { while (p.parent_id) p = S.places.find((x) => x.id === p.parent_id); return p.id; };
  // 每個區塊目前的項目：{id, name, sub 說明, find 搜尋用的文字}
  const items = (k) => (tab === 'tags' ? S.tags[k].map((t) => ({ id: t.id, name: t.name, icon: tagGlyph(k, t.name), sub: used(tagUse(k, t.name)), find: t.name, fixed: t.fixed }))
    : S.places.filter((p) => p.level === k && (k === 'country' || ((!pick.country || country(p) === pick.country) && (k === 'region' || !pick.region || p.parent_id === pick.region))))
      .map((p) => ({ id: p.id, name: p.name, icon: '', sub: [upName(p), used(placeUse(p))].filter(Boolean).join('　'), find: `${p.name} ${upName(p)}` })));
  const choose = (l, list, text) => { $(`[data-pick=${l}]`).innerHTML = `<option value="">全部${LABEL[l]}</option>` + list.map((p) => `<option value="${p.id}"${p.id === pick[l] ? ' selected' : ''}>${esc(text(p))}</option>`).join(''); };
  if (tab === 'options') {
    choose('country', children('country'), (p) => p.name);
    choose('region', S.places.filter((p) => p.level === 'region' && (!pick.country || p.parent_id === pick.country)), (p) => (pick.country ? p.name : `${upName(p)}／${p.name}`));
  }
  for (const k of boxes()) {
    const el = $(`[data-box=${k}]`), ul = $('.mlist', el), top = ul.scrollTop, rows = items(k), q = $('[data-q]', el).value, ok = matcher(q), list = rows.filter((x) => ok(norm(x.find)));
    $('[data-n]', el).textContent = q.trim() ? `${list.length}／${rows.length}` : rows.length;
    ul.innerHTML = list.map((x) => `<li data-id="${x.id}">${x.icon}<div class="grow"><b>${esc(x.name)}</b><small>${esc(x.sub)}</small></div>${x.fixed ? `<span class="tag" title="只能改顏色，不能改名、整併或刪除">固定標籤</span><button type="button" class="btn small" data-do="edit" aria-label="改${esc(x.name)}的顏色">顏色</button>` : [['edit', '編輯'], ...(tab === 'tags' ? [['merge', '整併']] : []), ['del', '刪除']].map(([a, t]) => `<button type="button" class="btn small${a === 'del' ? ' danger' : ''}" data-do="${a}" aria-label="${t}${esc(x.name)}">${t}</button>`).join('')}</li>`).join('')
      || `<li class="empty hint">${rows.length ? '沒有符合的項目' : `還沒有${tab === 'tags' ? noun(k) : LABEL[k]}`}</li>`;
    ul.scrollTop = top;
  }
}

/* ---------- 備份與 AI 連線 ---------- */
async function showBackup() {
  frame(`<section><h2>匯出備份</h2><p>目前有 ${S.spots.length} 筆旅遊資訊、${S.tips.length} 則旅遊tips、${S.proposals.length} 筆旅遊成員提案、${S.projects.length} 個旅遊規劃專案。</p>
      <a class="btn main" href="/api/export" download>一鍵匯出全部（.zip）</a>
      <p class="hint" style="margin:14px 0 4px">按一次就下載一個壓縮檔，裡面有：</p>
      <ul class="files"><li><b>旅遊規劃備份.xlsx</b>：完整備份，包含旅遊資訊、旅遊tips、旅遊成員提案、專案、共用選項和標籤，可以再匯入還原</li>
        <li><b>旅遊規劃備份.md</b>：純文字，方便閱讀、貼到筆記軟體，或交給 AI 參考</li>
        <li><b>CSV 資料夾</b>：一張表一個檔案，方便用其他軟體分析</li></ul></section>
    <section><h2>匯入</h2><p>選擇「匯出備份」下載的壓縮檔（.zip），或格式相同的 .xlsx 檔。選好檔案會先檢查，確認後才寫入，寫入前會自動備份。</p>
      <a class="btn" href="/api/template" download>下載匯入範本（.xlsx）</a>
      <div class="modes" role="radiogroup" aria-label="匯入方式"><label class="check"><input type="radio" name="mode" value="merge" checked><span><b>合併更新</b>：新增沒有 ID 的資料，修改 ID 相同的資料</span></label>
        <label class="check"><input type="radio" name="mode" value="replace"><span><b>完整還原</b>：清空目前資料，換成檔案的內容</span></label>
        <label class="check" id="simbox"><input type="checkbox" id="sim" checked><span>略過疑似重複的新增資料</span></label></div>
      <div class="dropzone" id="dz"><span id="fname">把 .zip 或 .xlsx 檔拖曳到這裡，或</span><button type="button" class="btn main" id="pick">選擇檔案</button><input type="file" id="file" accept=".zip,.xlsx" hidden></div>
      <div id="report"></div></section>
    <section><h2>AI 連線（MCP）</h2><p>讓 Claude 等 AI 工具查詢、新增、更新旅遊資訊、旅遊tips、旅遊成員提案與專案。AI 改完後，畫面會在幾秒內自動更新，每筆資料的「更新紀錄」都看得到 AI 改了什麼。</p><div id="mcp"></div></section>`);
  $('#pick').addEventListener('click', () => $('#file').click());
  $('#file').addEventListener('change', (e) => { choose(e.target.files[0]); e.target.value = ''; });
  const dz = $('#dz');
  dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('over'); });
  dz.addEventListener('dragleave', () => dz.classList.remove('over'));
  dz.addEventListener('drop', (e) => { e.preventDefault(); dz.classList.remove('over'); choose(e.dataTransfer.files[0]); });
  $$('[name=mode], #sim').forEach((x) => x.addEventListener('change', () => { $('#simbox').hidden = mode() === 'replace'; if (file) check(); }));
  await attempt(async () => {
    const m = await api('GET', 'mcp'), q = (s) => (/[\s&()［］]/.test(s) ? `"${s}"` : s);
    const box = (t) => `<div class="codebox"><pre>${esc(t)}</pre><button type="button" class="btn small" data-copy>複製</button></div>`;
    $('#mcp').innerHTML = `<h3>Claude Code</h3><p class="hint">在專案資料夾開啟 Claude Code 會自動讀取 .mcp.json，第一次使用時按同意即可。要在其他資料夾也能用，在終端機執行一次：</p>${box(`claude mcp add travel-planner --scope user -- ${q(m.python)} ${q(m.script)}`)}
      <h3>Claude Desktop</h3><p class="hint">加到設定檔 claude_desktop_config.json 的內容，存檔後重新啟動 Claude Desktop：</p>${box(JSON.stringify({ mcpServers: { 'travel-planner': { command: m.python, args: [m.script] } } }, null, 2))}
      <h3>可以這樣說</h3><ul style="padding-left:22px;color:var(--soft)"><li>「幫我查河口湖附近的景點，把說明補上最新的營業時間，並附上官網來源」</li><li>「把九州的美食和溫泉加進『2027 春 九州自駕』，排成 5 天」</li><li>「找出還沒定位的旅遊資訊，能確定地點的就補上座標」</li><li>「把下面的群組訊息整理成旅遊成員提案，記下是誰提的」（後面貼上聊天內容）</li></ul>`;
    $$('[data-copy]').forEach((b) => b.addEventListener('click', () => copy(b.previousElementSibling.textContent)));
  });
}
const mode = () => $('[name=mode]:checked').value;

function choose(f) {
  if (!f) return;
  if (!/\.(xlsx|zip)$/i.test(f.name)) return toast('請選擇「匯出備份」下載的 .zip，或 .xlsx 檔', true);
  file = f; $('#fname').textContent = `已選擇：${f.name}`; $('#pick').textContent = '改選其他檔案'; $('#pick').classList.remove('main');
  check();
}

async function check() {
  $('#report').innerHTML = '<div class="report">檢查中…</div>';
  try { checked = await api('POST', `import/check?mode=${mode()}&skip_similar=${$('#sim').checked ? 1 : 0}`, file); } catch (e) { $('#report').innerHTML = `<div class="report"><p class="err">${esc(e.message)}</p></div>`; return; }
  const r = checked, c = r.counts, n = c.spots_add + c.spots_update + c.projects_add + c.projects_update + c.items_add + c.items_update + c.tips_add + c.tips_update + c.project_tips_add + c.proposals_add + c.proposals_update + c.options_add, replace = r.mode === 'replace';
  const lost = `${r.current.spots} 筆旅遊資訊${r.current.tips ? `、${r.current.tips} 則旅遊tips` : ''}${r.current.proposals ? `、${r.current.proposals} 筆旅遊成員提案` : ''}與 ${r.current.projects} 個專案`;
  const nums = [['新增旅遊資訊', c.spots_add], ['修改旅遊資訊', c.spots_update], ['沒有變動', c.spots_same], ['新增專案', c.projects_add], ['修改專案', c.projects_update], ['加入專案景點', c.items_add], ['修改專案景點', c.items_update], ['新增旅遊tips', c.tips_add], ['修改旅遊tips', c.tips_update], ['沒有變動的tips', c.tips_same], ['加入專案tips', c.project_tips_add], ['新增旅遊成員提案', c.proposals_add], ['修改旅遊成員提案', c.proposals_update], ['沒有變動的提案', c.proposals_same], ['新增共用選項與標籤', c.options_add]].filter((x) => x[1]);
  const list = (title, rows, cls) => (rows.length ? `<div><p class="${cls}">${title}（${rows.length}）</p><div class="scroll" style="margin-top:6px"><ul>${rows.slice(0, 200).map((x) => `<li>${esc(x)}</li>`).join('')}</ul></div></div>` : '');
  $('#report').innerHTML = `<div class="report"><h3>檢查結果</h3>${replace ? `<p class="warn">完整還原會刪除目前的 ${lost}，換成檔案內容。</p>` : ''}
    <div class="nums">${nums.map(([t, v]) => `<span><b>${v}</b>${t}</span>`).join('')}</div>${n || replace || r.errors.length ? '' : '<p>檔案內容和目前資料相同，沒有需要匯入的項目。</p>'}
    ${list('有錯誤，請修正檔案後重新選擇', r.errors, 'err')}${list('請留意', r.warnings, 'warn')}
    ${r.preview.length ? `<div class="scroll"><table><thead><tr><th>動作</th><th>名稱</th><th>內容</th></tr></thead><tbody>${r.preview.map((x) => `<tr><td style="white-space:nowrap">${esc(x.action)}</td><td>${esc(x.name)}</td><td>${esc(x.detail)}</td></tr>`).join('')}</tbody></table></div>` : ''}
    <button type="button" class="btn main ${replace ? 'danger' : ''}" id="go" ${r.errors.length || (!n && !replace) ? 'disabled' : ''}>${replace ? '完整還原' : '確認匯入'}</button></div>`;
  $('#go').addEventListener('click', async () => {
    if (replace && !await confirmBox('完整還原', `<p>目前的 ${lost}會被取代。</p><p class="hint">還原前會先備份到 data/backups 資料夾。</p>`, '完整還原')) return;
    $('#go').disabled = true;
    const ok = await attempt(async () => { const d = await api('POST', 'import/apply', { key: r.key }); await reload(); toast('匯入完成'); await showBackup(); $('#report').innerHTML = `<div class="report"><p>匯入完成。匯入前的資料已備份為 data/backups/${esc(d.backup)}</p></div>`; });
    if (!ok) $('#go').disabled = false;
  });
}
export function refresh() { if (part) part.refresh(); else if (tab === 'tags' || tab === 'options') drawManage(); else if (tab !== 'backup') return; else if (!file) showBackup(); }
