"""匯出備份（一個 .zip，內含 .xlsx、.csv、.md）與匯入。"""
from __future__ import annotations

import csv
import io
import zipfile
import zlib
from datetime import date, timedelta
from urllib.parse import unquote

import xlsx
from store import DEFAULT_TAGS, LEVELS, LISTS, OLD_REGIONS, PLACE, PLACE_LABELS, PROPOSAL_LABELS, REGIONS, SPOT_LABELS, TAG_KINDS, TARGETS, TIP_LABELS, DataError, Store, clean_color, clean_day, clean_project, clean_proposal, clean_spot, clean_tip, need_place, now, option_name, proposal_key, settle_place, tidy

SHEET_SPOTS, SHEET_PROJECTS, SHEET_ITEMS, SHEET_HELP = "旅遊資訊", "旅遊規劃專案", "專案景點", "填寫說明"
SHEET_TIPS, SHEET_PTIPS, SHEET_PROPOSALS, SHEET_OPTIONS = "旅遊tips", "專案tips", "旅遊成員提案", "共用選項"

SPOT_COLS = [("id", "ID", 7)] + [(f, SPOT_LABELS[f], w) for f, w in (
    ("name", 30), ("name_local", 24), ("country", 9), ("region", 11), ("prefecture", 12), ("note", 60),
    ("memo", 30), ("lat", 11), ("lng", 11), ("geo_level", 10), ("geo_note", 24), ("tags", 24), ("sources", 60))]
SPOT_INFO = [("created_at", "建立時間", 19), ("updated_at", "更新時間", 19), ("updated_by", "更新者", 10)]
PROJECT_COLS = [("id", "專案ID", 8), ("name", "專案名稱", 30), ("start_date", "開始日期", 12), ("end_date", "結束日期", 12), ("note", "專案說明", 60)]
ITEM_COLS = [("project_id", "專案ID", 8), ("project_name", "專案名稱", 30), ("spot_id", "旅遊資訊ID", 11), ("proposal_id", "提案ID", 8), ("spot_name", "旅遊資訊名稱", 30),
             ("day", "第幾天", 8), ("seq", "順序", 8), ("memo", "行程備註", 50)]
TIP_COLS = [("id", "ID", 7)] + [(f, TIP_LABELS[f], w) for f, w in (("title", 36), ("country", 9), ("region", 11), ("prefecture", 12), ("content", 70), ("memo", 30), ("tags", 24), ("sources", 60))]
PROPOSAL_COLS = [("id", "ID", 7)] + [(f, PROPOSAL_LABELS[f], w) for f, w in (
    ("name", 30), ("name_local", 24), ("country", 9), ("region", 11), ("prefecture", 12), ("members", 20), ("note", 60), ("memo", 30), ("lat", 11), ("lng", 11),
    ("geo_level", 10), ("geo_note", 24), ("tags", 24), ("tip_tags", 24), ("sources", 60))] + [("spot_id", "旅遊資訊ID", 11), ("tip_id", "tipsID", 9)]
OLD_SPOT_COLS, OLD_TIP_COLS = [("type", "類型", 0)], [("category", "分類", 0)]         # 舊版匯出的檔案有這兩欄，匯入時併入標籤
OPTION_COLS = [("kind", "種類", 18), ("name", "名稱", 24), ("country", "所屬國家", 14), ("region", "所屬地區", 14), ("look", "圖示", 12), ("color", "顏色", 11)]
OPTION_KINDS = {**{PLACE_LABELS[f]: f for f in PLACE}, **{f"標籤（{v}）": k for k, v in TAG_KINDS.items()}}
PTIP_COLS = [("project_id", "專案ID", 8), ("project_name", "專案名稱", 30), ("tip_id", "tipsID", 9), ("proposal_id", "提案ID", 8), ("tip_title", "tips標題", 36)]

HELP = [
    ("使用方式", "這份檔案的格式和「設定 → 匯出備份」裡的 .xlsx 完全相同。填好後到「設定 → 匯入」選擇檔案，會先顯示檢查結果，確認後才寫入。"),
    ("新增資料", "ID 留空＝新增一筆。"),
    ("修改資料", "填入既有的 ID＝修改那一筆。空白的儲存格會把該欄清空；整欄刪掉則該欄維持原值。"),
    ("名稱", "必填。"),
    ("國家／地區／縣市", "旅遊資訊三欄都必填；旅遊tips 可以留空，但填了縣市就要有地區，填了地區就要有國家。日本的地區建議使用：" + "、".join(REGIONS) + "。填入還沒有的名稱，會自動加到共用選項。"),
    ("緯度／經度", "十進位度數，例：35.3606、138.7274。兩欄要同時填或同時留空；留空的資料不會出現在地圖上，但仍可查詢。"),
    ("定位精度", "精確＝座標就是該地點；概略＝以代表點標示（例如多景點的懶人包）；未定位＝沒有座標。"),
    ("標籤", "多個標籤用「、」分隔，第一個有圖示的標籤決定地圖上的圖示。旅遊資訊有圖示的標籤：" + "、".join(DEFAULT_TAGS["spots"]) + "。旅遊tips：" + "、".join(DEFAULT_TAGS["tips"]) + "。也可以自訂。「春季適合」「夏季適合」「秋季適合」「冬季適合」「去過想再次造訪」是固定的標籤，名稱不能修改。"),
    ("資料來源", "一行一個來源，格式：標題 | https://網址。同一格內換行請按 Alt+Enter。"),
    ("日期", "格式：2027-04-01。"),
    ("專案景點", "把旅遊資訊排進專案。專案與旅遊資訊可以填 ID；新增的資料還沒有 ID，改填名稱即可（要與另外兩張工作表的名稱一致）。排進專案的是旅遊成員提案時，改填「提案ID」，「旅遊資訊ID」留空。"),
    ("旅遊tips", "沒有具體地點的旅遊資訊。標題必填。"),
    ("專案tips", "把 tips 加進專案。填 ID 或名稱、標題都可以，規則和「專案景點」相同；提案也是填「提案ID」。"),
    ("旅遊成員提案", "一起旅遊的人提出想去的地方。名稱必填，國家、地區、縣市可以留空。「旅遊資訊標籤」「旅遊tips標籤」只能用清單裡已有的標籤；「旅遊成員」填還沒有的名字，會自動加到清單。「旅遊資訊ID」「tipsID」記錄提案已經複製成哪一筆，留空代表還沒有。"),
    ("共用選項", "國家、地區、縣市的上下層關係，以及三種標籤的清單。種類填：" + "、".join(OPTION_KINDS) + "。地區要填所屬國家；縣市要填所屬國家與所屬地區。標籤改過名稱時，「圖示」記錄它原本是哪個預設標籤。「顏色」是標籤自己選的顏色，格式像 #2C7A57，留空就用預設的顏色。合併更新只會加入還沒有的選項。"),
    ("不會匯入的欄位", "「建立時間」「更新時間」「更新者」只供參考。"),
]


def sources_text(sources) -> str:
    return "\n".join(f"{s['title']} | {s['url']}" for s in sources)


def _spot_row(s, cols):
    return [sources_text(s[f]) if f == "sources" else "、".join(s[f]) if f in LISTS else s[f] for f, *_ in cols]


def tables(store: Store) -> dict[str, tuple[list, list[list]]]:
    spots, projects, tips, proposals = store.spots(), store.projects(), store.tips(), store.proposals()
    own = {f"p{p['id']}": p["name"] for p in proposals}            # 專案裡的代號 → 名稱
    names, titles = {**own, **{s["id"]: s["name"] for s in spots}}, {**own, **{t["id"]: t["title"] for t in tips}}
    cols = SPOT_COLS + SPOT_INFO
    return {
        SHEET_SPOTS: (cols, [_spot_row(s, cols) for s in spots]),
        SHEET_PROJECTS: (PROJECT_COLS, [[p[f] for f, *_ in PROJECT_COLS] for p in projects]),
        SHEET_ITEMS: (ITEM_COLS, [[p["id"], p["name"], i["spot_id"], i["proposal_id"], names[i["key"]], i["day"], i["seq"], i["memo"]]
                                  for p in projects for i in p["items"]]),
        SHEET_TIPS: (TIP_COLS + SPOT_INFO, [_spot_row(t, TIP_COLS + SPOT_INFO) for t in tips]),
        SHEET_PTIPS: (PTIP_COLS, [[p["id"], p["name"], None if proposal_key(i) else i, proposal_key(i), titles[i]] for p in projects for i in p["tips"]]),
        SHEET_PROPOSALS: (PROPOSAL_COLS + SPOT_INFO, [_spot_row(p, PROPOSAL_COLS + SPOT_INFO) for p in proposals]),
        SHEET_OPTIONS: (OPTION_COLS, option_rows(store)),
    }


def option_rows(store: Store) -> list[list]:
    tree = store.tree()
    rows = [["國家", c, "", "", "", ""] for c in tree] + [["地區", r, c, "", "", ""] for c, v in tree.items() for r in v]
    by_id = {p["id"]: p for p in store.places()}
    for p in by_id.values():
        if p["level"] == "prefecture":
            region = by_id[p["parent_id"]]
            rows.append(["縣市", p["name"], by_id[region["parent_id"]]["name"], region["name"], "", ""])
    return rows + [[f"標籤（{TAG_KINDS[k]}）", t["name"], "", "", t["look"], t["color"]] for k, v in store.tags().items() for t in v]


def to_xlsx(data: dict) -> bytes:
    sheets = []
    for name, (cols, rows) in data.items():
        at = {f: k for k, (f, *_) in enumerate(cols)}
        choices = {at["region"]: REGIONS, at["geo_level"]: LEVELS} if "geo_level" in at else {at["kind"]: list(OPTION_KINDS)} if "kind" in at else {}
        sheets.append({"name": name, "header": [c[1] for c in cols], "rows": rows, "widths": [c[2] for c in cols], "choices": choices})
    sheets.append({"name": SHEET_HELP, "header": ["項目", "說明"], "rows": [list(h) for h in HELP], "widths": [18, 110], "plain": True})
    return xlsx.write(sheets)


def export_all(store: Store) -> bytes:
    """一鍵匯出：把所有格式的檔案放進一個 .zip。"""
    data = tables(store)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("旅遊規劃備份.xlsx", to_xlsx(data))
        z.writestr("旅遊規劃備份.md", export_md(store))
        for name, (cols, rows) in data.items():
            z.writestr(f"CSV/{name}.csv", to_csv(cols, rows))
    return out.getvalue()


def find_xlsx(blob: bytes) -> bytes:
    """匯入時可以直接選「匯出備份」的 .zip：取出裡面的 .xlsx。本來就是 .xlsx 的原樣回傳。"""
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            if "[Content_Types].xml" in z.namelist():
                return blob
            found = [i for i in z.infolist() if i.filename.lower().endswith(".xlsx") and not i.filename.split("/")[-1].startswith("._")]
            if len(found) != 1:
                raise DataError("這個壓縮檔裡找不到備份的 .xlsx，請選擇「匯出備份」下載的 .zip")
            if found[0].file_size > xlsx.MAX_UNZIPPED:
                raise DataError("檔案解壓縮後太大")
            return z.read(found[0])
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error):
        return blob                                # 不是壓縮檔或已損壞：交給後面的檢查回報


def template_xlsx() -> bytes:
    return to_xlsx({SHEET_SPOTS: (SPOT_COLS + SPOT_INFO, []), SHEET_PROJECTS: (PROJECT_COLS, []), SHEET_ITEMS: (ITEM_COLS, []),
                    SHEET_TIPS: (TIP_COLS + SPOT_INFO, []), SHEET_PTIPS: (PTIP_COLS, []), SHEET_PROPOSALS: (PROPOSAL_COLS + SPOT_INFO, []), SHEET_OPTIONS: (OPTION_COLS, [])})


def to_csv(cols: list, rows: list[list]) -> bytes:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([c[1] for c in cols])
    w.writerows(rows)
    return out.getvalue().encode("utf-8-sig")      # 加 BOM，Excel 直接開啟才不會變亂碼


def _md(v) -> str:
    return str("" if v is None else v).replace("\\", "\\\\").replace("|", "\\|").replace("\n", "<br>")


def export_md(store: Store) -> bytes:
    spots, projects = store.spots(), store.projects()
    by_id = {s["id"]: s for s in spots}
    tips = store.tips()
    titles = {t["id"]: t["title"] for t in tips}
    proposals = store.proposals()
    own = {f"p{p['id']}": p for p in proposals}
    links = lambda sources: "、".join(f"[{_md(x['title'])}]({x['url']})" if x["url"].startswith("http") else _md(x["title"]) for x in sources)
    out = ["# 旅遊規劃工具備份", "", f"匯出時間：{now()}　旅遊資訊 {len(spots)} 筆、旅遊tips {len(tips)} 則、旅遊成員提案 {len(proposals)} 筆、旅遊規劃專案 {len(projects)} 個", "", "## 旅遊規劃專案", ""]
    if not projects:
        out += ["（沒有專案）", ""]
    for p in projects:
        out += [f"### {_md(p['name'])}", ""]
        if p["start_date"] or p["end_date"]:
            out.append(f"- 日期：{p['start_date'] or '未定'} ～ {p['end_date'] or '未定'}")
        if p["note"]:
            out.append(f"- 說明：{_md(p['note'])}")
        out.append(f"- 景點：{len(p['items'])} 筆")
        if p["tips"]:
            out.append("- 旅遊tips：" + "、".join(_md(f"{own[i]['name']}（旅遊成員提案）" if i in own else titles[i]) for i in p["tips"]))
        out.append("")
        if p["items"]:
            out += ["| 第幾天 | 順序 | ID | 名稱 | 縣市 | 標籤 | 行程備註 |", "|---|---|---|---|---|---|---|"]
            for i in p["items"]:
                s = own.get(i["key"]) or by_id[i["key"]]
                out.append(f"| {i['day'] or '未排'} | {i['seq']} | {'提案 ' if i['proposal_id'] else ''}{s['id']} | {_md(s['name'])} | {_md(s['prefecture'])} | {_md('、'.join(s['tags']))} | {_md(i['memo'])} |")
            out.append("")
    out += ["## 旅遊tips", ""]
    if not tips:
        out += ["（沒有旅遊tips）", ""]
    for t in tips:
        out += [f"### {_md(t['title'])}", ""]
        out += ["- 地點：" + _md("・".join(t[f] for f in PLACE if t[f]))] if t["country"] else []
        out += [f"- 標籤：{_md('、'.join(t['tags']))}"] if t["tags"] else []
        out += ["- 資料來源：" + links(t["sources"])] if t["sources"] else []
        out += ["", *(f"> {_md(line)}" for line in t["content"].split("\n"))] if t["content"] else []
        out += ["", f"備註：{_md(t['memo'])}"] if t["memo"] else []
        out.append("")
    out += ["## 旅遊成員提案", ""]
    if not proposals:
        out += ["（沒有旅遊成員提案）", ""]
    for p in proposals:
        joined = [f"{title}「{_md(got)}」" for (col, title), got in zip(TARGETS.values(), ((by_id.get(p["spot_id"]) or {}).get("name"), titles.get(p["tip_id"]))) if got]
        out += [f"### {_md(p['name'])}", ""]
        for label, text in (("旅遊成員", _md("、".join(p["members"]))), ("地點", _md("・".join(p[f] for f in PLACE if p[f]))), ("標籤", _md("、".join(dict.fromkeys(p["tags"] + p["tip_tags"])))),
                            ("座標", f"{p['lat']}, {p['lng']}" if p["lat"] is not None else ""), ("資料來源", links(p["sources"])), ("已新增至", "、".join(joined))):
            out += [f"- {label}：{text}"] if text else []
        out += ["", *(f"> {_md(line)}" for line in p["note"].split("\n"))] if p["note"] else []
        out += ["", f"備註：{_md(p['memo'])}"] if p["memo"] else []
        out.append("")
    out += ["## 旅遊資訊", ""]
    group = lambda s: s["region"] or (f"{s['country']}（未指定地區）" if s["country"] == "日本" else s["country"]) or "未指定國家"
    regions = [r for r in REGIONS if any(group(s) == r for s in spots)]
    regions += sorted({group(s) for s in spots} - set(regions))
    for r in regions:
        rows = [s for s in spots if group(s) == r]
        out += [f"### {_md(r)}（{len(rows)} 筆）", "",
                "| ID | 名稱 | 原文名稱 | 國家 | 縣市 | 標籤 | 說明 | 備註 | 座標 | 定位 | 資料來源 |", "|" + "---|" * 11]
        for s in rows:
            pos = f"{s['lat']}, {s['lng']}" if s["lat"] is not None else ""
            level = s["geo_level"] + (f"（{s['geo_note']}）" if s["geo_note"] else "")
            # 離線彙整檔的網址只有本工具開著時才有效，在 .md 裡只寫檔名
            cites = "<br>".join(f"{_md(x['title'])}（{_md(unquote(x['url'][9:]))}）" if x["url"].startswith("/sources/") else f"[{_md(x['title'])}]({x['url']})" for x in s["sources"])
            out.append("| " + " | ".join([str(s["id"]), _md(s["name"]), _md(s["name_local"]), _md(s["country"]), _md(s["prefecture"]), _md("、".join(s["tags"])),
                                          _md(s["note"]), _md(s["memo"]), pos, _md(level), cites]) + " |")
        out.append("")
    return "\n".join(out).encode("utf-8")


# ---------- 匯入 ----------
def _records(rows: list[list], cols) -> tuple[list[tuple[int, dict]], list[str]]:
    """依標題列對應欄位，回傳 [(Excel 列號, {欄位: 值})]。"""
    if not rows:
        return [], []
    label = {c[1]: c[0] for c in cols}
    fields = [label.get(str(h).strip()) if h is not None else None for h in rows[0]]
    unknown = [str(h) for h, f in zip(rows[0], fields) if h is not None and str(h).strip() and not f]
    out = []
    for n, row in enumerate(rows[1:], 2):
        rec = {f: (row[k] if k < len(row) else None) for k, f in enumerate(fields) if f}
        if any(v is not None and str(v).strip() for v in rec.values()):
            out.append((n, rec))
    return out, unknown


def _id(v):
    if v is None or str(v).strip() == "":
        return None
    try:
        number = float(v)
        if number != int(number) or number <= 0:
            raise ValueError
    except (TypeError, ValueError):
        raise DataError(f"ID 必須是正整數：{v}") from None
    return int(number)


def _plain(v):
    """Excel 會把純數字的文字讀成 1.0，還原成 1。"""
    return str(int(v)) if isinstance(v, float) and v == int(v) else v


def _seq(v):
    try:
        return None if v is None or str(v).strip() == "" else int(float(v))
    except ValueError:
        raise DataError(f"「順序」必須是數字：{v}") from None


def _date(v):
    return (date(1899, 12, 30) + timedelta(days=int(v))).isoformat() if isinstance(v, float) else v


def plan(store: Store, blob: bytes, mode: str, skip_similar: bool) -> dict:
    """檢查匯入檔並排出要做的事，不寫入。mode：merge 合併更新、replace 完整還原。"""
    if mode not in ("merge", "replace"):
        raise DataError("匯入方式不正確")
    try:
        book = xlsx.read(find_xlsx(blob))
    except xlsx.XlsxError as e:
        raise DataError(str(e)) from None
    if not {SHEET_SPOTS, SHEET_PROJECTS, SHEET_ITEMS, SHEET_TIPS, SHEET_PTIPS, SHEET_PROPOSALS, SHEET_OPTIONS} & set(book):
        raise DataError(f"檔案裡找不到「{SHEET_SPOTS}」「{SHEET_TIPS}」「{SHEET_PROPOSALS}」「{SHEET_PROJECTS}」「{SHEET_ITEMS}」任一張工作表，請使用匯入範本")
    if mode == "replace" and SHEET_SPOTS not in book:
        raise DataError(f"「完整還原」需要「{SHEET_SPOTS}」工作表")

    errors, warnings = [], []
    fresh = mode == "replace"
    old_spots = [] if fresh else store.spots()
    old_projects = [] if fresh else store.projects()
    spots = {s["id"]: s for s in old_spots}
    projects = {p["id"]: p for p in old_projects}
    clear_tips = fresh and SHEET_TIPS in book              # 舊版的備份檔沒有 tips，還原時保留目前的 tips
    clear_proposals = fresh and SHEET_PROPOSALS in book    # 旅遊成員提案也一樣
    steps = {"spots": [], "projects": [], "items": [], "tips": [], "project_tips": [], "proposals": [], "options": []}     # 每個步驟：(動作, ID 或 None, 資料)
    preview = []

    def records(sheet, cols):
        recs, unknown = _records(book.get(sheet, []), cols)
        if unknown:
            warnings.append(f"「{sheet}」有不認得的欄位，已忽略：{'、'.join(unknown)}")
        return recs

    # 共用選項：先處理，後面的資料才知道有哪些國家、地區、縣市
    clear_options = fresh and SHEET_OPTIONS in book        # 舊版的備份檔沒有這張表，還原時保留目前的選項
    tree, have_tags = store.tree(), {k: {t["name"] for t in v} for k, v in store.tags().items()}
    if clear_options:
        tree, have_tags = {}, {k: set() for k in TAG_KINDS}
    for n, rec in records(SHEET_OPTIONS, OPTION_COLS):
        where = f"「{SHEET_OPTIONS}」第 {n} 列"
        try:
            kind = OPTION_KINDS.get(str(rec.get("kind") or "").strip())
            if not kind:
                raise DataError(f"「種類」只能是：{'、'.join(OPTION_KINDS)}")
            name = option_name(_plain(rec.get("name")), "名稱", 100)
            if kind in TAG_KINDS:
                if name not in have_tags[kind]:
                    have_tags[kind].add(name)
                    look = str(rec.get("look") or "").strip()
                    steps["options"].append(("add", kind, (name, look if look in DEFAULT_TAGS[kind] else "", clean_color(rec["color"]) if "color" in rec else None)))
                continue
            up = [str(_plain(rec.get(f)) or "").strip() for f in PLACE[:PLACE.index(kind)]]
            if not all(up):
                raise DataError(f"{PLACE_LABELS[kind]}「{name}」要填所屬的{'與'.join(PLACE_LABELS[f] for f in PLACE[:len(up)])}")
            if OLD_REGIONS & {*up, name}:
                raise DataError("「全日本」「非日本」已停用，請直接用國家區分")
            path = [*up, name]
            known = len(path) == 1 and name in tree or len(path) == 2 and name in tree.get(up[0], {}) or len(path) == 3 and name in tree.get(up[0], {}).get(up[1], ())
            if not known:
                branch = tree.setdefault(path[0], {})
                if len(path) > 1:
                    leaf = branch.setdefault(path[1], set())
                    if len(path) > 2:
                        leaf.add(path[2])
                steps["options"].append(("add", "place", path))
        except DataError as e:
            errors.append(f"{where}：{e}")

    lacking = []

    def settle(clean, rec, base=None, must=False):
        """補上或檢查三層關係；這次出現的新名稱，後面的列也能使用。must：國家、地區、縣市必填（旅遊資訊）。"""
        settle_place(clean, tree, set(rec))
        if must and not all(clean[f] for f in PLACE):
            if fresh:                                      # 還原舊的備份檔：先照原樣還原，再提醒使用者補
                lacking.append(clean["name"])
            elif not base or any(clean[f] != base[f] for f in PLACE):
                need_place(clean)
        if clean["country"]:
            branch = tree.setdefault(clean["country"], {})
            if clean["region"]:
                branch.setdefault(clean["region"], set()).update({clean["prefecture"]} - {""})
        return clean

    # 旅遊資訊
    names, seen, same = {}, set(), 0          # names：名稱 → 這次匯入後可以對應到的 ID 或新增序號
    for s in old_spots:
        names.setdefault(s["name"], []).append(s["id"])
    for n, rec in records(SHEET_SPOTS, SPOT_COLS + SPOT_INFO + OLD_SPOT_COLS):
        where = f"「{SHEET_SPOTS}」第 {n} 列"
        try:
            sid = _id(rec.pop("id", None))
            if sid and sid in seen:
                raise DataError(f"ID {sid} 重複出現")
            data = {f: (v if f in ("lat", "lng") else _plain(v)) for f, v in rec.items() if f in SPOT_LABELS or f == "type"}
            base = spots.get(sid)
            clean = settle(clean_spot(data, {f: base[f] for f in SPOT_LABELS} if base else None), data, base, True)
            have_tags["spots"].update(clean["tags"])
            if sid:
                seen.add(sid)
            if base:
                diff = [SPOT_LABELS[f] for f in SPOT_LABELS if clean[f] != base[f]]
                if not diff:
                    same += 1
                    continue
                if clean["name"] != base["name"]:
                    warnings.append(f"{where}：ID {sid} 目前是「{base['name']}」，匯入後會改名為「{clean['name']}」")
                steps["spots"].append(("update", sid, {f: clean[f] for f in SPOT_LABELS}))
                preview.append({"action": "修改", "name": clean["name"], "detail": "、".join(diff)})
                continue
            if not sid and not fresh:
                twins = store.similar(clean, old_spots)
                if twins:
                    text = f"{where}「{clean['name']}」疑似與既有的 ID {twins[0]['id']}「{twins[0]['name']}」重複"
                    warnings.append(text + ("，已略過" if skip_similar else "，仍會新增"))
                    if skip_similar:
                        names.setdefault(clean["name"], []).append(twins[0]["id"])
                        continue
            key = sid or f"new{len(steps['spots'])}"
            steps["spots"].append(("add", key, {f: clean[f] for f in SPOT_LABELS}))
            names.setdefault(clean["name"], []).append(key)
            spots[key] = clean
            preview.append({"action": "新增", "name": clean["name"], "detail": "、".join(x for x in (clean["region"], clean["prefecture"], *clean["tags"][:3]) if x)})
        except DataError as e:
            errors.append(f"{where}：{e}")

    # 專案
    pnames = {p["name"]: p["id"] for p in old_projects}
    for n, rec in records(SHEET_PROJECTS, PROJECT_COLS):
        where = f"「{SHEET_PROJECTS}」第 {n} 列"
        try:
            pid = _id(rec.pop("id", None))
            for f in ("start_date", "end_date"):
                if f in rec:
                    rec[f] = _date(rec[f])
            rec = {f: _plain(v) for f, v in rec.items()}
            if not pid and str(rec.get("name") or "").strip() in pnames:
                pid = pnames[str(rec["name"]).strip()]        # 沒填 ID 但同名：視為同一個專案
            base = projects.get(pid)
            clean = clean_project(rec, base)
            if pnames.get(clean["name"], pid) != pid:
                raise DataError(f"專案名稱「{clean['name']}」重複")
            if base:
                if any(clean[f] != base[f] for f in clean):
                    steps["projects"].append(("update", pid, clean))
                    preview.append({"action": "修改專案", "name": clean["name"], "detail": ""})
            else:
                pid = pid or f"new{len(steps['projects'])}"
                steps["projects"].append(("add", pid, clean))
                preview.append({"action": "新增專案", "name": clean["name"], "detail": ""})
            projects[pid] = {**(base or {"items": []}), **clean}
            pnames[clean["name"]] = pid
        except DataError as e:
            errors.append(f"{where}：{e}")

    # 旅遊tips
    old_tips = [] if clear_tips else store.tips()
    tips, tnames, tseen, tsame = {t["id"]: t for t in old_tips}, {}, set(), 0
    for t in old_tips:
        tnames.setdefault(t["title"], []).append(t["id"])
    for n, rec in records(SHEET_TIPS, TIP_COLS + SPOT_INFO + OLD_TIP_COLS):
        where = f"「{SHEET_TIPS}」第 {n} 列"
        try:
            tid = _id(rec.pop("id", None))
            if tid and tid in tseen:
                raise DataError(f"ID {tid} 重複出現")
            base = tips.get(tid)
            data = {f: _plain(v) for f, v in rec.items() if f in TIP_LABELS or f == "category"}
            clean = settle(clean_tip(data, {f: base[f] for f in TIP_LABELS} if base else None), data)
            have_tags["tips"].update(clean["tags"])
            if tid:
                tseen.add(tid)
            if base:
                diff = [TIP_LABELS[f] for f in TIP_LABELS if clean[f] != base[f]]
                if not diff:
                    tsame += 1
                    continue
                if clean["title"] != base["title"]:
                    warnings.append(f"{where}：ID {tid} 目前是「{base['title']}」，匯入後標題會改為「{clean['title']}」")
                steps["tips"].append(("update", tid, clean))
                preview.append({"action": "修改tips", "name": clean["title"], "detail": "、".join(diff)})
                continue
            if not tid and not clear_tips:
                twins = store.similar_tips(clean, old_tips)
                if twins:
                    text = f"{where}「{clean['title']}」疑似與既有的 ID {twins[0]['id']}「{twins[0]['title']}」重複"
                    warnings.append(text + ("，已略過" if skip_similar else "，仍會新增"))
                    if skip_similar:
                        tnames.setdefault(clean["title"], []).append(twins[0]["id"])
                        continue
            key = tid or f"new{len(steps['tips'])}"
            steps["tips"].append(("add", key, clean))
            tnames.setdefault(clean["title"], []).append(key)
            tips[key] = clean
            preview.append({"action": "新增tips", "name": clean["title"], "detail": "、".join(clean["tags"][:3])})
        except DataError as e:
            errors.append(f"{where}：{e}")

    # 旅遊成員提案：可能已經複製成上面的某一筆旅遊資訊或 tips，所以放在它們後面
    old_proposals = [] if clear_proposals else store.proposals()
    proposals, pseen, psame, onames = {p["id"]: p for p in old_proposals}, set(), 0, {}      # onames：名稱 → 提案的 ID 或新增序號
    for p in old_proposals:
        onames.setdefault(p["name"], []).append(p["id"])
    for n, rec in records(SHEET_PROPOSALS, PROPOSAL_COLS + SPOT_INFO):
        where = f"「{SHEET_PROPOSALS}」第 {n} 列"
        try:
            pid = _id(rec.pop("id", None))
            if pid and pid in pseen:
                raise DataError(f"ID {pid} 重複出現")
            base = proposals.get(pid)
            data = {f: (v if f in ("lat", "lng") else _plain(v)) for f, v in rec.items() if f in PROPOSAL_LABELS}
            clean = settle(clean_proposal(data, base), data)
            for kind, f in (("spots", "tags"), ("tips", "tip_tags")):
                if bad := [t for t in clean[f] if t not in have_tags[kind]]:
                    raise DataError(f"「{PROPOSAL_LABELS[f]}」只能用清單裡已有的標籤，找不到「{bad[0]}」")
            for (f, title), have in zip(TARGETS.values(), (spots, tips)):
                clean[f] = _id(rec[f]) if f in rec else base[f] if base else None
                if clean[f] is not None and clean[f] not in have:
                    raise DataError(f"找不到「{title}」ID {clean[f]}")
            if pid:
                pseen.add(pid)
            names_ = {**PROPOSAL_LABELS, "spot_id": "旅遊資訊ID", "tip_id": "tipsID"}
            if base:
                diff = [t for f, t in names_.items() if clean[f] != base[f]]
                if not diff:
                    psame += 1
                    continue
                if clean["name"] != base["name"]:
                    warnings.append(f"{where}：ID {pid} 目前是「{base['name']}」，匯入後會改名為「{clean['name']}」")
                steps["proposals"].append(("update", pid, clean))
                preview.append({"action": "修改提案", "name": clean["name"], "detail": "、".join(diff)})
                continue
            if not pid and not clear_proposals:
                twins = store.similar_proposals(clean, old_proposals)
                if twins:
                    warnings.append(f"{where}「{clean['name']}」疑似與既有的 ID {twins[0]['id']}「{twins[0]['name']}」重複" + ("，已略過" if skip_similar else "，仍會新增"))
                    if skip_similar:
                        onames.setdefault(clean["name"], []).append(twins[0]["id"])
                        continue
            key = pid or f"new{len(steps['proposals'])}"
            steps["proposals"].append(("add", key, clean))
            onames.setdefault(clean["name"], []).append(key)
            proposals[key] = clean
            preview.append({"action": "新增提案", "name": clean["name"], "detail": "、".join(clean["members"][:3])})
        except DataError as e:
            errors.append(f"{where}：{e}")

    def own_proposal(rec, name):
        """專案的一列放的是哪一筆提案：填了提案ID 就用它，兩種 ID 都沒填時用名稱找。得到代號，不是提案得到 None。"""
        oid = _id(rec.get("proposal_id"))
        if oid is None:
            found = list(dict.fromkeys(onames.get(name, [])))
            if not found:
                return None
            if len(found) > 1:
                raise DataError(f"有 {len(found)} 筆提案都叫「{name}」，請改填提案ID")
            oid = found[0]
        if oid not in proposals:
            raise DataError(f"找不到提案 ID {oid}")
        return f"p{oid}"

    # 專案景點
    for n, rec in records(SHEET_ITEMS, ITEM_COLS):
        where = f"「{SHEET_ITEMS}」第 {n} 列"
        try:
            pid, sid = _id(rec.get("project_id")), _id(rec.get("spot_id"))
            pname, sname = str(_plain(rec.get("project_name")) or "").strip(), str(_plain(rec.get("spot_name")) or "").strip()
            if pid is None:
                pid = pnames.get(pname)
            if pid not in projects:
                raise DataError(f"找不到專案「{pname or rec.get('project_id') or '（空白）'}」")
            if sid is None and _id(rec.get("proposal_id")) is None:
                found = names.get(sname, [])
                if len(found) > 1:
                    raise DataError(f"有 {len(found)} 筆旅遊資訊都叫「{sname}」，請改填旅遊資訊ID")
                sid = found[0] if found else None
            if sid is None:
                sid = own_proposal(rec, sname)
            if sid not in spots and not str(sid).startswith("p"):
                raise DataError(f"找不到旅遊資訊「{sname or rec.get('spot_id') or '（空白）'}」")
            if sid in projects[pid].get("tips", []) and proposal_key(sid):
                raise DataError(f"提案「{sname}」在這個專案的旅遊tips 裡，要先移出專案才能排進行程")
            new = {"day": clean_day(rec.get("day")), "seq": _seq(rec.get("seq")), "memo": tidy(_plain(rec.get("memo")))}
            old = next((i for i in projects[pid].get("items", []) if i["key"] == sid), None)
            if old and old["day"] == new["day"] and old["memo"] == new["memo"] and new["seq"] in (None, old["seq"]):
                continue
            steps["items"].append(("update" if old else "add", (pid, sid), new))
        except DataError as e:
            errors.append(f"{where}：{e}")

    # 專案tips
    for n, rec in records(SHEET_PTIPS, PTIP_COLS):
        where = f"「{SHEET_PTIPS}」第 {n} 列"
        try:
            pid, tid = _id(rec.get("project_id")), _id(rec.get("tip_id"))
            pname, title = str(_plain(rec.get("project_name")) or "").strip(), str(_plain(rec.get("tip_title")) or "").strip()
            if pid is None:
                pid = pnames.get(pname)
            if pid not in projects:
                raise DataError(f"找不到專案「{pname or rec.get('project_id') or '（空白）'}」")
            if tid is None and _id(rec.get("proposal_id")) is None:
                found = list(dict.fromkeys(tnames.get(title, [])))
                if len(found) > 1:
                    raise DataError(f"有 {len(found)} 則 tips 的標題都是「{title}」，請改填 tipsID")
                tid = found[0] if found else None
            if tid is None:
                tid = own_proposal(rec, title)
            if tid not in tips and not str(tid).startswith("p"):
                raise DataError(f"找不到旅遊tips「{title or rec.get('tip_id') or '（空白）'}」")
            if str(tid).startswith("p") and (any(i["key"] == tid for i in projects[pid].get("items", [])) or any(k == (pid, tid) for _, k, _ in steps["items"])):
                raise DataError(f"提案「{title}」已經在這個專案的行程裡，不能同時放在旅遊tips")
            if tid not in projects[pid].get("tips", []) and ("add", (pid, tid), None) not in steps["project_tips"]:
                steps["project_tips"].append(("add", (pid, tid), None))
        except DataError as e:
            errors.append(f"{where}：{e}")

    count = lambda k, a: sum(1 for x in steps[k] if x[0] == a)
    current = {"spots": len(store.spots()), "projects": len(store.projects()), "tips": len(store.tips()) if clear_tips else 0,
               "proposals": len(store.proposals()) if clear_proposals else 0}      # 完整還原時會被取代的筆數
    if fresh and not clear_tips and old_tips:
        warnings.append(f"檔案裡沒有「{SHEET_TIPS}」工作表，目前的 {len(old_tips)} 則 tips 會保留")
    if fresh and not clear_proposals and old_proposals:
        warnings.append(f"檔案裡沒有「{SHEET_PROPOSALS}」工作表，目前的 {len(old_proposals)} 筆提案會保留，但不會再標示「已新增至旅遊資訊瀏覽」，也不在任何專案裡")
    if lacking:
        warnings.append(f"有 {len(lacking)} 筆旅遊資訊缺少國家、地區或縣市，還原後請補上：{'、'.join(lacking[:5])}{'…' if len(lacking) > 5 else ''}")
    if fresh and not steps["projects"] and current["projects"]:
        warnings.append(f"檔案裡沒有專案，還原後目前的 {current['projects']} 個專案會被刪除")
    return {
        "mode": mode, "clear_tips": clear_tips, "clear_proposals": clear_proposals, "clear_options": clear_options, "steps": steps, "errors": errors, "warnings": warnings, "preview": preview, "current": current,
        "counts": {"spots_add": count("spots", "add"), "spots_update": count("spots", "update"), "spots_same": same,
                   "projects_add": count("projects", "add"), "projects_update": count("projects", "update"),
                   "items_add": count("items", "add"), "items_update": count("items", "update"),
                   "tips_add": count("tips", "add"), "tips_update": count("tips", "update"), "tips_same": tsame, "project_tips_add": count("project_tips", "add"),
                   "proposals_add": count("proposals", "add"), "proposals_update": count("proposals", "update"), "proposals_same": psame,
                   "options_add": len(steps["options"])},
    }


def apply(store: Store, p: dict, by: str) -> dict:
    if p["errors"]:
        raise DataError("匯入檔還有錯誤，請修正後再匯入")
    from datetime import datetime
    saved = store.backup("before-import-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    ids, pids, tids, oids = {}, {}, {}, {}
    real = lambda key, other: f"p{oids.get(key[1:]) or key[1:]}" if isinstance(key, str) and key[0] == "p" else other.get(key, key)      # 檢查時的代號 → 寫入後的代號
    with store.tx() as c:
        colors = [(t["color"], k, t["name"]) for k, v in store.tags().items() for t in v if t["color"]]
        if p["mode"] == "replace":
            for t in ("project_tips", "project_spots", "project_proposals", "projects", *(("proposals",) if p["clear_proposals"] else ()), "spots", *(("tips",) if p["clear_tips"] else ())):
                c.execute(f"DELETE FROM {t}")
            # 還原後 ID 可能代表別的資料：舊的異動紀錄保留在總覽，但不再連到個別資料
            c.execute("UPDATE changes SET spot_id=0")
            c.execute("UPDATE events SET item_id=0" + ("" if p["clear_proposals"] else " WHERE kind<>'proposals'"))
            if p["clear_tips"]:
                c.execute("UPDATE tip_changes SET tip_id=0")
            if p["clear_options"]:
                c.execute("DELETE FROM places")
                c.execute("DELETE FROM tags")
        for _, kind, value in p["steps"]["options"]:
            if kind == "place":
                store._keep_place(c, *value)
            else:
                store._keep_tags(c, kind, [value[0]])
                c.execute("UPDATE tags SET look=CASE ? WHEN '' THEN look ELSE ? END,color=? WHERE kind=? AND name=?", (value[1], value[1], value[2] or "", kind, value[0]))
        if p["clear_options"]:
            store._keep_used(c)                            # 保留下來的 tips 或提案用到的選項與標籤
        store._keep_fixed(c)
        given = {(kind, value[0]) for _, kind, value in p["steps"]["options"] if kind != "place" and value[2] is not None}
        c.executemany("UPDATE tags SET color=? WHERE kind=? AND name=?", [x for x in colors if x[1:] not in given])      # 檔案沒有寫顏色的標籤（較舊的備份檔），保留目前的顏色
        # 先寫有指定 ID 的，避免新配發的 ID 和檔案裡的 ID 撞號
        for action, key, data in sorted(p["steps"]["spots"], key=lambda s: isinstance(s[1], str)):
            if action == "add":
                ids[key] = store.add_spot(data, by, c, key if isinstance(key, int) else None, loose=True)["id"]
            else:
                store.update_spot(key, data, by, c, loose=True)
        for action, key, data in sorted(p["steps"]["projects"], key=lambda s: isinstance(s[1], str)):
            if action == "add":
                pids[key] = store.add_project(data, by, c, key if isinstance(key, int) else None)
            else:
                store.update_project(key, data, by, c)
        for action, key, data in sorted(p["steps"]["tips"], key=lambda s: isinstance(s[1], str)):
            if action == "add":
                tids[key] = store.add_tip(data, by, c, key if isinstance(key, int) else None)["id"]
            else:
                store.update_tip(key, data, by, c)
        for action, key, data in sorted(p["steps"]["proposals"], key=lambda s: isinstance(s[1], str)):
            links, data = {f: data[f] for f in ("spot_id", "tip_id")}, {f: data[f] for f in PROPOSAL_LABELS}
            i = store.add_proposal(data, by, c, key if isinstance(key, int) else None)["id"] if action == "add" else store.update_proposal(key, data, by, c)["id"]
            oids[str(key)] = i
            c.execute("UPDATE proposals SET spot_id=?,tip_id=? WHERE id=?", (links["spot_id"], links["tip_id"], i))
        with store._planning(c, by, *{pids.get(pid, pid): 1 for _, (pid, _), _ in p["steps"]["items"]}):      # 每個專案只記一次前後差異
            for action, (pid, sid), data in p["steps"]["items"]:
                pid, sid = pids.get(pid, pid), real(sid, ids)
                if action == "add":
                    store.put_items(pid, [sid], None, data["day"], data["memo"], c)
                store.update_item(pid, sid, data, None, c)
        for _, (pid, tid), _ in p["steps"]["project_tips"]:
            store.put_tips(pids.get(pid, pid), [real(tid, tids)], by, c)
        n = p["counts"]
        what = {"旅遊資訊": (n["spots_add"], n["spots_update"]), "旅遊tips": (n["tips_add"], n["tips_update"]), "旅遊成員提案": (n["proposals_add"], n["proposals_update"]), "專案": (n["projects_add"], n["projects_update"])}
        detail = {k: [None, "、".join(f"{t} {x} 筆" for t, x in zip(("新增", "修改"), v) if x)] for k, v in what.items() if any(v)}
        if n["options_add"]:
            detail["標籤與選項"] = [None, f"新增 {n['options_add']} 個"]
        store._event(c, "system", 0, "完整還原" if p["mode"] == "replace" else "合併更新", by, "匯入", detail)
    return {"counts": p["counts"], "backup": saved.name}
