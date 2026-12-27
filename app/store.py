"""資料層：SQLite 的讀寫、檢查與備份。網頁伺服器與 MCP 伺服器共用同一套規則。"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "travel.db"
SEED_DB = ROOT / "seed" / "travel.db"                 # GitHub 版附的景點資料；其他版本沒有這個檔案
KEEP_BACKUPS = 30

REGIONS = ["北海道", "東北", "關東", "東京", "富士山", "中部北陸", "關西", "中國", "四國", "九州", "沖繩"]
# 新資料庫預設的共用選項：日本的地區與縣市（可以在「設定 → 共用選項管理」修改）
JAPAN = {
    "北海道": "北海道", "東北": "青森 岩手 宮城 秋田 山形 福島", "關東": "茨城 栃木 群馬 埼玉 千葉 神奈川", "東京": "東京", "富士山": "山梨 靜岡",
    "中部北陸": "新潟 富山 石川 福井 長野 岐阜 靜岡 愛知", "關西": "三重 滋賀 京都 大阪 兵庫 奈良 和歌山", "中國": "鳥取 島根 岡山 廣島 山口",
    "四國": "德島 香川 愛媛 高知", "九州": "福岡 佐賀 長崎 熊本 大分 宮崎 鹿兒島", "沖繩": "沖繩",
}
PLACE = ("country", "region", "prefecture")            # 三層：國家 → 地區 → 縣市
PLACE_LABELS = {"country": "國家", "region": "地區", "prefecture": "縣市"}
OLD_REGIONS = {"全日本", "非日本"}                      # 舊版用過、已停用的地區
TAG_KINDS = {"spots": "旅遊資訊", "tips": "旅遊tips", "members": "旅遊成員"}
TABLES = ("spots", "tips", "proposals")                # 有國家、地區、縣市的資料表
# 每種標籤用在哪個資料表的哪個欄位。旅遊成員提案引用前兩種標籤，所以標籤改名、整併、刪除時要一起更新
TAG_USE = {"spots": (("spots", "tags"), ("proposals", "tags")), "tips": (("tips", "tags"), ("proposals", "tip_tags")), "members": (("proposals", "members"),)}
LISTS = ("tags", "tip_tags", "members", "sources")     # 內容是清單、以 JSON 儲存的欄位
SCHEMA_VERSION = 3
LEVELS = ["精確", "概略", "未定位"]
# 預設的標籤，各有自己的圖示與顏色（樣式在 mapcore.js 的 TYPE、tips.js 的 LOOK）
DEFAULT_TAGS = {
    "spots": ["絕景", "展望夜景", "神社寺廟", "溫泉", "住宿", "美食", "體驗", "交通", "城市", "建築藝術", "懶人包",
              "春季適合", "夏季適合", "秋季適合", "冬季適合", "去過想再次造訪"],
    "tips": ["行程攻略", "交通票券", "住宿訂房", "費用預算", "行李", "App工具", "美食", "購物", "時機天氣", "注意事項"],
    "members": [],                                     # 旅遊成員沒有預設，由使用者自己新增
}
# 固定的標籤：一定存在，可以改顏色，不能改名、整併或刪除；不用來決定圖示（只有固定標籤時例外）。清單依這裡的順序排在最後
FIXED_TAGS = {"spots": ["春季適合", "夏季適合", "秋季適合", "冬季適合", "去過想再次造訪"], "tips": [], "members": []}
PERSONAL_TAGS = {"去過想再次造訪"}                     # 使用者的個人紀錄，打包分享時不帶出去
OLD_LABEL = {"spots": "type", "tips": "category"}      # 舊版的「類型」「分類」，已併入標籤

# 欄位 → 畫面與匯出檔用的名稱
SPOT_LABELS = {
    "name": "名稱", "name_local": "原文名稱", "country": "國家", "region": "地區", "prefecture": "縣市",
    "note": "說明", "memo": "備註", "lat": "緯度", "lng": "經度", "geo_level": "定位精度", "geo_note": "定位說明",
    "tags": "標籤", "sources": "資料來源",
}
TEXT_LIMITS = {"name": 200, "name_local": 200, "country": 50, "region": 50, "prefecture": 100,
               "note": 5000, "memo": 5000, "geo_note": 300}
# 旅遊tips：沒有具體地點的旅遊資訊
TIP_LABELS = {"title": "標題", "country": "國家", "region": "地區", "prefecture": "縣市", "content": "內容", "memo": "備註", "tags": "標籤", "sources": "資料來源"}
TIP_LIMITS = {"title": 200, "country": 50, "region": 50, "prefecture": 100, "content": 10000, "memo": 5000}
# 旅遊成員提案：欄位和旅遊資訊相同，另外引用旅遊tips 的標籤，並記下是誰提的
PROPOSAL_LABELS = {**SPOT_LABELS, "tags": "旅遊資訊標籤", "tip_tags": "旅遊tips標籤", "members": "旅遊成員"}
TARGETS = {"spots": ("spot_id", "旅遊資訊瀏覽"), "tips": ("tip_id", "旅遊tips")}      # 提案可以複製過去的地方：記錄用的欄位、名稱
LABELS, LIMITS = {**TIP_LABELS, **SPOT_LABELS}, {**TIP_LIMITS, **TEXT_LIMITS}
PROJECT_LABELS = {"name": "專案名稱", "start_date": "開始日期", "end_date": "結束日期", "note": "說明"}
# 異動紀錄的類型；旅遊資訊記在 changes、旅遊tips 記在 tip_changes，其他記在 events
LOG_KINDS = {"spots": "旅遊資訊", "tips": "旅遊tips", "proposals": "旅遊成員提案", "project": "旅遊規劃專案", "option": "標籤與選項", "system": "匯入與其他"}
DEFAULT_NAME = "使用者"                                # 還沒填名字時，異動紀錄用的名稱
MERGE_MINUTES = 10                                     # 同一人連續安排行程，間隔在這個時間內的合併成一筆紀錄

SCHEMA = """
CREATE TABLE IF NOT EXISTS spots(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL, name_local TEXT NOT NULL DEFAULT '',
  country TEXT NOT NULL DEFAULT '', region TEXT NOT NULL DEFAULT '', prefecture TEXT NOT NULL DEFAULT '',
  type TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', memo TEXT NOT NULL DEFAULT '',
  lat REAL, lng REAL, geo_level TEXT NOT NULL DEFAULT '未定位', geo_note TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '[]', sources TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS projects(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE, start_date TEXT NOT NULL DEFAULT '', end_date TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS project_spots(
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  spot_id INTEGER NOT NULL REFERENCES spots(id) ON DELETE CASCADE,
  day INTEGER, seq INTEGER NOT NULL DEFAULT 0, memo TEXT NOT NULL DEFAULT '', added_at TEXT NOT NULL,
  PRIMARY KEY(project_id, spot_id)
);
CREATE TABLE IF NOT EXISTS changes(
  id INTEGER PRIMARY KEY AUTOINCREMENT, spot_id INTEGER NOT NULL, spot_name TEXT NOT NULL,
  at TEXT NOT NULL, by TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS changes_spot ON changes(spot_id);
CREATE TABLE IF NOT EXISTS tips(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL, category TEXT NOT NULL DEFAULT '',
  country TEXT NOT NULL DEFAULT '', region TEXT NOT NULL DEFAULT '', prefecture TEXT NOT NULL DEFAULT '', content TEXT NOT NULL DEFAULT '', memo TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '[]', sources TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS project_tips(
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  tip_id INTEGER NOT NULL REFERENCES tips(id) ON DELETE CASCADE,
  added_at TEXT NOT NULL, PRIMARY KEY(project_id, tip_id)
);
CREATE TABLE IF NOT EXISTS tip_changes(
  id INTEGER PRIMARY KEY AUTOINCREMENT, tip_id INTEGER NOT NULL, tip_title TEXT NOT NULL,
  at TEXT NOT NULL, by TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS tip_changes_tip ON tip_changes(tip_id);
CREATE TABLE IF NOT EXISTS proposals(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL, name_local TEXT NOT NULL DEFAULT '',
  country TEXT NOT NULL DEFAULT '', region TEXT NOT NULL DEFAULT '', prefecture TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '', memo TEXT NOT NULL DEFAULT '',
  lat REAL, lng REAL, geo_level TEXT NOT NULL DEFAULT '未定位', geo_note TEXT NOT NULL DEFAULT '',
  tags TEXT NOT NULL DEFAULT '[]', tip_tags TEXT NOT NULL DEFAULT '[]', members TEXT NOT NULL DEFAULT '[]', sources TEXT NOT NULL DEFAULT '[]',
  spot_id INTEGER REFERENCES spots(id) ON DELETE SET NULL, tip_id INTEGER REFERENCES tips(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS project_proposals(
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  proposal_id INTEGER NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
  day INTEGER, seq INTEGER NOT NULL DEFAULT 0, memo TEXT NOT NULL DEFAULT '', as_tip INTEGER NOT NULL DEFAULT 0, added_at TEXT NOT NULL,
  PRIMARY KEY(project_id, proposal_id)
);
CREATE TABLE IF NOT EXISTS places(
  id INTEGER PRIMARY KEY AUTOINCREMENT, level TEXT NOT NULL, name TEXT NOT NULL,
  parent_id INTEGER REFERENCES places(id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX IF NOT EXISTS places_name ON places(COALESCE(parent_id, 0), name);
CREATE TABLE IF NOT EXISTS tags(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, name TEXT NOT NULL, look TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT '', UNIQUE(kind, name));
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, item_id INTEGER NOT NULL DEFAULT 0, name TEXT NOT NULL,
  at TEXT NOT NULL, by TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS events_item ON events(kind, item_id);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT OR IGNORE INTO meta VALUES('revision', '0');
"""

# 專案裡的一筆資料用代號 key 表示：提案是 p 加 ID（例：p5）；其他是 ID，在行程裡指旅遊資訊、在 tips 裡指旅遊tips
PLAN_ITEMS = """SELECT * FROM (
  SELECT p.project_id, p.spot_id key, s.name, p.day, p.seq, p.memo, p.added_at FROM project_spots p JOIN spots s ON s.id=p.spot_id
  UNION ALL SELECT p.project_id, 'p' || p.proposal_id, s.name, p.day, p.seq, p.memo, p.added_at FROM project_proposals p JOIN proposals s ON s.id=p.proposal_id WHERE NOT p.as_tip
) WHERE project_id=? ORDER BY day IS NULL, day, seq, added_at, key"""
PLAN_TIPS = """SELECT key, name FROM (
  SELECT p.project_id, p.tip_id key, t.title name, 0 part, p.rowid n FROM project_tips p JOIN tips t ON t.id=p.tip_id
  UNION ALL SELECT p.project_id, 'p' || p.proposal_id, s.name, 1, p.rowid FROM project_proposals p JOIN proposals s ON s.id=p.proposal_id WHERE p.as_tip
) WHERE project_id=? ORDER BY part, n"""


def proposal_key(key) -> int | None:
    """代號是提案時得到提案 ID，其他是 None。"""
    return int(key[1:]) if isinstance(key, str) and key[:1] == "p" and key[1:].isdigit() else None


def slot(key) -> tuple[str, str, int]:
    """行程裡的一筆資料存在哪裡：(資料表, 欄位, ID)"""
    pid = proposal_key(key)
    return ("project_proposals", "proposal_id", pid) if pid else ("project_spots", "spot_id", int(key))


# 專案安排的資料表 → (資料本身的資料表, 欄位)。移出專案時整列記下來，復原時才能回到原本的天數、順序與行程備註
PLAN_ROWS = {"project_spots": ("spots", ("spot_id", "day", "seq", "memo", "added_at")), "project_tips": ("tips", ("tip_id", "added_at")),
             "project_proposals": ("proposals", ("proposal_id", "day", "seq", "memo", "as_tip", "added_at"))}


class DataError(ValueError):
    """使用者看得懂的資料錯誤（訊息直接顯示在畫面上）。"""


class Conflict(DataError):
    """同樣的內容剛被改過（AI 或其他視窗），要先問過使用者才能覆蓋。info 會一起交給網頁。"""

    def __init__(self, text: str, info: dict):
        super().__init__(text)
        self.info = info


def check_clash(old: dict, new: dict, base: dict | None, labels: dict, by: str = "", at: str = ""):
    """base 是使用者打開表單時看到的內容。要改的欄位在這段時間被 AI 或其他視窗改過，就不直接覆蓋。"""
    hit = [f for f in base or {} if f in labels and old[f] != base[f] and old[f] != new[f]]
    if hit:
        raise Conflict("同樣的內容剛被改過", {"conflict": {"by": by, "at": at, "fields": [{"label": labels[f], "now": old[f], "mine": new[f]} for f in hit]}})


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------- 欄位檢查 ----------
_JUNK = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")


def tidy(value) -> str:
    """統一換行並去掉看不見的控制字元（它們無法存進 .xlsx，會讓備份還原後不一致）。"""
    return _JUNK.sub("", str("" if value is None else value).replace("\r\n", "\n").replace("\r", "\n")).strip()


def clean_text(value, field: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, (str, int, float)):
        raise DataError(f"「{LABELS.get(field, field)}」必須是文字")
    text = tidy(value)
    if len(text) > LIMITS.get(field, 5000):
        raise DataError(f"「{LABELS.get(field, field)}」太長（上限 {LIMITS.get(field, 5000)} 字）")
    return text


def clean_coord(value, field: str) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise DataError(f"「{SPOT_LABELS[field]}」必須是數字：{value}") from None
    limit = 90 if field == "lat" else 180
    if not -limit <= number <= limit:
        raise DataError(f"「{SPOT_LABELS[field]}」超出範圍（-{limit}～{limit}）：{value}")
    return round(number, 6)


def clean_tags(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(v, (str, int, float)) for v in value):
        raise DataError("「標籤」格式不正確")
    out = []
    for item in (part for v in value for part in re.split(r"[、,，\n]", tidy(v))):
        tag = item.strip()
        if tag and tag not in out:
            out.append(tag[:50])
    return out


def clean_sources(value) -> list[dict]:
    """接受 [{title,url}]、網址清單，或「標題 | 網址」每行一筆的文字。"""
    if value is None:
        return []
    if isinstance(value, str):
        value = [v for v in value.split("\n") if v.strip()]
    if not isinstance(value, list):
        raise DataError("「資料來源」格式不正確")
    out, seen = [], set()
    for item in value:
        if isinstance(item, str):
            title, _, url = item.rpartition("|")
            item = {"title": title, "url": url}
        if not isinstance(item, dict):
            raise DataError("「資料來源」格式不正確")
        url, title = re.sub(r"\s", "%20", tidy(item.get("url"))).replace("|", "%7C"), " ".join(tidy(item.get("title")).split())
        if not url and not title:
            continue
        if not is_source_url(url):
            raise DataError(f"資料來源的網址必須以 http:// 或 https:// 開頭：{url or title}")
        if url in seen:
            continue
        seen.add(url)
        out.append({"title": (title or guess_title(url))[:200], "url": url})
    return out


def is_source_url(url: str) -> bool:
    if url.startswith("/sources/"):           # 專案內的離線彙整檔
        return ".." not in url
    parts = urlparse(url)
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def guess_title(url: str) -> str:
    host = urlparse(url).netloc.removeprefix("www.")
    return "Instagram 原始貼文" if host == "instagram.com" else host or "離線彙整檔"


def drop_old_region(d: dict) -> dict:
    """舊資料的「全日本」「非日本」不是真正的地區：改成只留國家。"""
    if d["region"] in OLD_REGIONS:
        d["country"] = d["country"] or ("日本" if d["region"] == "全日本" else "")
        d["region"] = d["prefecture"] = ""
    return d


def need_place(d: dict) -> dict:
    """旅遊資訊一定要有國家、地區、縣市。"""
    lack = [PLACE_LABELS[f] for f in PLACE if not d[f]]
    if lack:
        raise DataError(f"請填寫{'、'.join(lack)}（國家、地區、縣市都必填）")
    return d


def merge_label(data: dict, kind: str, base: dict | None) -> dict:
    """舊版的「類型」「分類」現在也是標籤：放在標籤的最前面。舊的備份檔與彙整 HTML 仍會用到。"""
    field = OLD_LABEL[kind]
    if field not in data:
        return data
    data = dict(data)
    first = clean_tags(data.pop(field))
    data["tags"] = clean_tags(first + clean_tags(data["tags"] if "tags" in data else (base or {}).get("tags")))
    return data


def settle_place(d: dict, tree: dict, given=()) -> dict:
    """讓國家、地區、縣市符合三層關係。上一層沒填時，選項裡只有一種可能就自動補上，否則請使用者填。

    given：這次有給的欄位。只改了地區而沒給縣市時，不屬於新地區的舊縣市會清空（國家同理）。"""
    c, r, p = (d[k] for k in PLACE)
    if "country" in given and "region" not in given and r and r not in tree.get(c, {}):
        r = p = ""
    if "region" in given and "prefecture" not in given and p and p not in tree.get(c, {}).get(r, ()):
        p = ""
    if r and not c:
        found = [k for k, v in tree.items() if r in v and (not p or p in v[r])] or [k for k, v in tree.items() if r in v]
        if len(found) != 1:
            raise DataError(f"填了地區「{r}」，也要填國家")
        c = found[0]
    if p and not r:
        found = [(k, q) for k, v in tree.items() if not c or k == c for q, names in v.items() if p in names]
        if len(found) != 1:
            raise DataError(f"填了縣市「{p}」，也要填地區" + (f"（可能是：{'、'.join(q for _, q in found)}）" if found else ""))
        c, r = found[0]
    d.update(country=c, region=r, prefecture=p)
    return d


def option_name(value, label: str, limit: int = 50) -> str:
    name = " ".join(tidy(value).split())
    if not name:
        raise DataError(f"「{label}」不可空白")
    if len(name) > limit:
        raise DataError(f"「{label}」太長（上限 {limit} 字）")
    return name


def clean_color(value) -> str:
    """標籤的顏色 #RRGGBB；空白代表用預設的顏色。"""
    color = tidy(value).upper()
    if color and not re.fullmatch(r"#[0-9A-F]{6}", color):
        raise DataError(f"顏色的格式要像 #2C7A57：{color[:20]}")
    return color


def clean_spot(data: dict, base: dict | None = None) -> dict:
    """把輸入合併到既有資料上並檢查；沒有給的欄位維持原值。"""
    data = merge_label(data, "spots", base)
    unknown = set(data) - set(SPOT_LABELS)
    if unknown:
        raise DataError(f"不認得的欄位：{'、'.join(sorted(unknown))}")
    spot = dict(base) if base else {"tags": [], "sources": [], "lat": None, "lng": None, "geo_level": ""}
    for field in TEXT_LIMITS:
        if field in data or not base:
            spot[field] = clean_text(data.get(field), field)
    drop_old_region(spot)
    for field in ("lat", "lng"):
        if field in data:
            spot[field] = clean_coord(data[field], field)
    if "tags" in data:
        spot["tags"] = clean_tags(data["tags"])
    if "sources" in data:
        spot["sources"] = clean_sources(data["sources"])
    if not spot["name"]:
        raise DataError("「名稱」不可空白")
    if (spot["lat"] is None) != (spot["lng"] is None):
        raise DataError("緯度與經度必須同時填寫，或同時留空")
    level = clean_text(data["geo_level"], "geo_level") if "geo_level" in data else spot["geo_level"]
    if level and level not in LEVELS:
        raise DataError(f"「定位精度」只能是：{'、'.join(LEVELS)}")
    if spot["lat"] is None:
        level = "未定位"
    elif level not in ("精確", "概略"):
        level = "精確"
    spot["geo_level"] = level
    return spot


def clean_tip(data: dict, base: dict | None = None) -> dict:
    """旅遊tips 的檢查，規則和旅遊資訊相同，只是沒有座標。"""
    data = merge_label(data, "tips", base)
    unknown = set(data) - set(TIP_LABELS)
    if unknown:
        raise DataError(f"不認得的欄位：{'、'.join(sorted(unknown))}")
    tip = dict(base) if base else {"tags": [], "sources": []}
    for field in TIP_LIMITS:
        if field in data or not base:
            tip[field] = clean_text(data.get(field), field)
    drop_old_region(tip)
    if "tags" in data:
        tip["tags"] = clean_tags(data["tags"])
    if "sources" in data:
        tip["sources"] = clean_sources(data["sources"])
    if not tip["title"]:
        raise DataError("「標題」不可空白")
    return tip


def clean_proposal(data: dict, base: dict | None = None) -> dict:
    """旅遊成員提案的檢查，規則和旅遊資訊相同，只是國家、地區、縣市可以先不填。"""
    own = {f: data[f] for f in ("tip_tags", "members") if f in data}
    p = clean_spot({k: v for k, v in data.items() if k not in own}, {f: base[f] for f in SPOT_LABELS} if base else None)
    for f in ("tip_tags", "members"):
        p[f] = clean_tags(own[f]) if f in own else list(base[f]) if base else []
    return p


def proposal_as(p: dict, kind: str) -> dict:
    """提案新增至旅遊資訊（spots）或旅遊tips（tips）時，要帶過去的內容。"""
    if kind == "spots":
        return {f: p[f] for f in SPOT_LABELS}
    return {"title": p["name"], **{f: p[f] for f in PLACE}, "content": p["note"], "memo": p["memo"], "tags": p["tip_tags"], "sources": p["sources"]}


def clean_name(value) -> str:
    """異動紀錄用的名字；空白代表用預設的「使用者」。"""
    name = " ".join(tidy(value).split())
    if len(name) > 20:
        raise DataError("名字最多 20 個字")
    if name.casefold() in ("ai", "html 匯入"):
        raise DataError(f"「{name}」是工具保留的名稱，請換一個")
    return name


def clean_date(value, label: str) -> str:
    text = str(value or "").strip().replace("/", "-")
    if not text:
        return ""
    try:
        return date.fromisoformat("-".join(p.zfill(2) for p in text.split(" ")[0].split("-"))).isoformat()
    except ValueError:
        raise DataError(f"「{label}」不是正確的日期（例：2027-04-01）：{value}") from None


def clean_project(data: dict, base: dict | None = None) -> dict:
    base = base or {"name": "", "start_date": "", "end_date": "", "note": ""}
    out = {
        "name": " ".join(tidy(data.get("name", base["name"])).split()),
        "start_date": clean_date(data.get("start_date", base["start_date"]), "開始日期"),
        "end_date": clean_date(data.get("end_date", base["end_date"]), "結束日期"),
        "note": tidy(data.get("note", base["note"])),
    }
    if not out["name"]:
        raise DataError("「專案名稱」不可空白")
    if len(out["name"]) > 100:
        raise DataError("「專案名稱」太長（上限 100 字）")
    if out["start_date"] and out["end_date"] and out["start_date"] > out["end_date"]:
        raise DataError("結束日期不可早於開始日期")
    return out


def clean_day(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        day = int(float(value))
    except (TypeError, ValueError):
        raise DataError(f"「第幾天」必須是數字：{value}") from None
    if not 0 <= day <= 366:
        raise DataError(f"「第幾天」必須在 1～366 之間：{value}")
    return day or None


class Store:
    def __init__(self, path: Path | str = DEFAULT_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path == DEFAULT_DB and not self.path.exists() and SEED_DB.exists():
            self._copy_seed()
        with self._connect() as c:
            c.executescript(SCHEMA)
            outdated = self._outdated(c)
        if outdated:
            self._upgrade()

    def _copy_seed(self):
        """第一次啟動：把附的資料複製成自己的資料庫。先複製到暫存檔再改名，網頁與 MCP 同時啟動時才不會讀到一半。"""
        part = self.path.with_name(f"{self.path.name}.{os.getpid()}.part")
        shutil.copyfile(SEED_DB, part)
        try:
            os.rename(part, self.path)
        except FileExistsError:                            # 另一個程式先做好了
            part.unlink()

    def _outdated(self, c) -> bool:
        """還是舊格式，或有資料用到選項裡沒有的名稱（例如舊版程式還開著時寫入的）。"""
        row = c.execute("SELECT value FROM meta WHERE key='schema'").fetchone()
        if not row or int(row[0]) < SCHEMA_VERSION or "color" not in {r["name"] for r in c.execute("PRAGMA table_info(tags)")}:
            return True
        tree = self._tree(c)
        for table in TABLES:
            if table in OLD_LABEL and c.execute(f"SELECT 1 FROM {table} WHERE {OLD_LABEL[table]}<>'' LIMIT 1").fetchone():
                return True
            for country, region, pref in c.execute(f"SELECT DISTINCT country,region,prefecture FROM {table}"):
                if region in OLD_REGIONS or country and (country not in tree or region and (region not in tree[country] or pref and pref not in tree[country][region])):
                    return True
        for kind, uses in TAG_USE.items():
            names = {r[0] for r in c.execute("SELECT name FROM tags WHERE kind=?", (kind,))}
            if not names.issuperset(FIXED_TAGS[kind]) or any(not names.issuperset(json.loads(r[0])) for table, col in uses for r in c.execute(f"SELECT DISTINCT {col} FROM {table}")):
                return True
        return False

    def _upgrade(self):
        """第一次用新版開啟：補上欄位，並從現有資料建立共用選項與標籤。有資料時先備份。"""
        with self._connect() as c:
            c.execute("BEGIN IMMEDIATE")                                # 網頁與 MCP 可能同時啟動：後到的會等前一個做完，再檢查一次
            try:
                if self._outdated(c):
                    if c.execute("SELECT 1 FROM spots UNION ALL SELECT 1 FROM tips UNION ALL SELECT 1 FROM proposals LIMIT 1").fetchone():
                        self.backup(f"before-update-{datetime.now():%Y%m%d-%H%M%S}")
                    have = {r["name"] for r in c.execute("PRAGMA table_info(tips)")}
                    for f in PLACE:
                        if f not in have:
                            c.execute(f"ALTER TABLE tips ADD COLUMN {f} TEXT NOT NULL DEFAULT ''")
                    have = {r["name"] for r in c.execute("PRAGMA table_info(tags)")}
                    for f in ("look", "color"):
                        if f not in have:
                            c.execute(f"ALTER TABLE tags ADD COLUMN {f} TEXT NOT NULL DEFAULT ''")
                    row = c.execute("SELECT value FROM meta WHERE key='schema'").fetchone()
                    version = int(row[0]) if row else 0
                    if version < 3:                                     # 預設標籤（舊版的類型、分類）排在前面，原有的標籤接在後面
                        for kind, names in DEFAULT_TAGS.items():
                            old = [r["name"] for r in c.execute("SELECT name FROM tags WHERE kind=? ORDER BY id", (kind,))]
                            c.execute("DELETE FROM tags WHERE kind=?", (kind,))
                            self._keep_tags(c, kind, names + old)
                    if version < 2:
                        for region, names in JAPAN.items():
                            for name in names.split():
                                self._keep_place(c, "日本", region, name)
                    tree = self._tree(c)
                    for table, label in OLD_LABEL.items():
                        for r in c.execute(f"SELECT id,{label} label,tags FROM {table} WHERE {label}<>''").fetchall():
                            tags = clean_tags([r["label"], *json.loads(r["tags"])])
                            c.execute(f"UPDATE {table} SET tags=?,{label}='' WHERE id=?", (json.dumps(tags, ensure_ascii=False), r["id"]))
                    for table in TABLES:
                        for r in c.execute(f"SELECT id,country,region,prefecture FROM {table}").fetchall():
                            new = drop_old_region(dict(r))
                            try:
                                new = settle_place(new, tree)
                            except DataError:
                                pass                                    # 看不出屬於哪個國家或地區的，維持原樣，由使用者補
                            if any(new[f] != r[f] for f in PLACE):
                                c.execute(f"UPDATE {table} SET country=?,region=?,prefecture=? WHERE id=?", (*(new[f] for f in PLACE), r["id"]))
                    self._keep_used(c)
                    self._keep_fixed(c)
                    c.execute("INSERT OR REPLACE INTO meta VALUES('schema',?)", (str(SCHEMA_VERSION),))
                    c.execute("UPDATE meta SET value=CAST(value AS INTEGER)+1 WHERE key='revision'")
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK")
                raise

    # ---------- 連線、交易、備份 ----------
    @contextmanager
    def _connect(self):
        c = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        try:
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys=ON")
            yield c
        finally:
            c.close()

    @contextmanager
    def tx(self):
        """寫入交易：全部成功才寫入，並把版本號加一（網頁靠它發現 AI 改了資料）。"""
        self.backup_daily()
        with self._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
                c.execute("UPDATE meta SET value=CAST(value AS INTEGER)+1 WHERE key='revision'")
                c.execute("COMMIT")
            except sqlite3.IntegrityError as e:
                c.execute("ROLLBACK")
                if "projects.name" in str(e):
                    raise DataError("已經有同名的旅遊規劃專案") from None
                raise
            except BaseException:
                c.execute("ROLLBACK")
                raise

    def backup(self, tag: str) -> Path:
        folder = self.path.parent / "backups"
        folder.mkdir(exist_ok=True)
        target = folder / f"{self.path.stem}-{tag}.db"
        with self._connect() as src:
            dst = sqlite3.connect(target)
            try:
                src.backup(dst)
            finally:
                dst.close()
        # 刪除選項前的備份另外計算，連續刪除很多個時才不會把每日備份擠掉
        kind = f"{self.path.stem}-before-delete-"
        same = [p for p in folder.glob(f"{self.path.stem}-*.db") if p.name.startswith(kind) == target.name.startswith(kind)]
        for old in sorted(same, key=lambda p: p.stat().st_mtime)[:-KEEP_BACKUPS]:
            old.unlink(missing_ok=True)
        return target

    def backup_daily(self):
        """每天第一次修改前，先留一份當時的資料庫。"""
        tag = date.today().strftime("%Y%m%d")
        if (self.path.parent / "backups" / f"{self.path.stem}-{tag}.db").exists():
            return
        with self._connect() as c:
            empty = not c.execute("SELECT 1 FROM spots UNION ALL SELECT 1 FROM tips UNION ALL SELECT 1 FROM proposals LIMIT 1").fetchone()
        if not empty:
            self.backup(tag)

    def revision(self) -> int:
        with self._connect() as c:
            return int(c.execute("SELECT value FROM meta WHERE key='revision'").fetchone()[0])

    # ---------- 共用選項（國家 → 地區 → 縣市）與標籤 ----------
    def places(self) -> list[dict]:
        with self._connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM places ORDER BY id")]

    def tags(self) -> dict[str, list[dict]]:
        with self._connect() as c:
            rows = {k: [{**dict(r), "fixed": r["name"] in FIXED_TAGS[k]} for r in c.execute("SELECT id,name,look,color FROM tags WHERE kind=? ORDER BY id", (k,))] for k in TAG_KINDS}
        return {k: sorted(v, key=lambda t: FIXED_TAGS[k].index(t["name"]) if t["fixed"] else -1) for k, v in rows.items()}      # 固定的標籤排在最後

    @staticmethod
    def _tree(c) -> dict[str, dict[str, set]]:
        """{國家: {地區: {縣市}}}"""
        rows = {r["id"]: r for r in c.execute("SELECT * FROM places ORDER BY id")}
        out = {r["name"]: {} for r in rows.values() if r["level"] == "country"}
        for r in rows.values():
            if r["level"] == "region":
                out[rows[r["parent_id"]]["name"]][r["name"]] = set()
        for r in rows.values():
            if r["level"] == "prefecture":
                region = rows[r["parent_id"]]
                out[rows[region["parent_id"]]["name"]][region["name"]].add(r["name"])
        return out

    def tree(self) -> dict[str, dict[str, set]]:
        with self._connect() as c:
            return self._tree(c)

    @staticmethod
    def _keep_place(c, *path):
        """資料用到、但選項裡還沒有的國家／地區／縣市，自動加進共用選項。"""
        parent = None
        for level, name in zip(PLACE, path):
            if not name:
                break
            row = c.execute("SELECT id FROM places WHERE COALESCE(parent_id,0)=? AND name=?", (parent or 0, name)).fetchone()
            parent = row[0] if row else c.execute("INSERT INTO places(level,name,parent_id) VALUES(?,?,?)", (level, name, parent)).lastrowid

    @staticmethod
    def _keep_tags(c, kind, names):
        """look 是圖示：記錄預設標籤的名稱，改名後才能維持原本的圖示與顏色。"""
        c.executemany("INSERT OR IGNORE INTO tags(kind,name,look) VALUES(?,?,?)", [(kind, n, n if n in DEFAULT_TAGS[kind] else "") for n in names])

    def _keep_used(self, c):
        """把資料用到、但清單裡沒有的選項與標籤都補進清單。"""
        for table in TABLES:
            for r in c.execute(f"SELECT country,region,prefecture,COUNT(*) n FROM {table} GROUP BY 1,2,3 ORDER BY n DESC").fetchall():
                self._keep_place(c, *(r[f] for f in PLACE))
        for kind, uses in TAG_USE.items():
            for table, col in uses:
                for r in c.execute(f"SELECT {col} FROM {table} ORDER BY id").fetchall():
                    self._keep_tags(c, kind, json.loads(r[0]))

    def _keep_fixed(self, c):
        """確保固定的標籤存在，並有自己的圖示。"""
        for kind, names in FIXED_TAGS.items():
            self._keep_tags(c, kind, names)
            c.executemany("UPDATE tags SET look=name WHERE kind=? AND name=?", [(kind, n) for n in names])

    def main_tag(self, kind: str):
        """回傳函式：從一筆資料的標籤找出決定圖示的那一個（最先出現、有圖示的），得到 (標籤名稱, 圖示)。"""
        looks = {t["name"]: t["look"] for t in self.tags()[kind] if t["look"]}

        def pick(tags):
            tags = [t for t in tags if t not in FIXED_TAGS[kind]] or tags
            name = next((t for t in tags if t in looks), tags[0] if tags else "")
            return name, looks.get(name, name)
        return pick

    @staticmethod
    def _tag_names(c, kind: str) -> set[str]:
        return {r[0] for r in c.execute("SELECT name FROM tags WHERE kind=?", (kind,))}

    def _keep_options(self, c, kind: str, d: dict, tags: list[str], by: str):
        """這筆資料用到、但清單裡還沒有的選項與標籤：加進清單，並記到異動紀錄。"""
        path, tree, have = [d[f] for f in PLACE if d[f]], self._tree(c), self._tag_names(c, kind)
        known = not path or path[0] in tree and (len(path) < 2 or path[1] in tree[path[0]]) and (len(path) < 3 or path[2] in tree[path[0]][path[1]])
        new = ([] if known else [f"{PLACE_LABELS[PLACE[len(path) - 1]]}：{'／'.join(path)}"]) + [f"標籤：{t}（{TAG_KINDS[kind]}）" for t in tags if t not in have]
        self._keep_place(c, *path)
        self._keep_tags(c, kind, tags)
        for name in new:
            self._event(c, "option", 0, name, by, "新增", {})

    @staticmethod
    def _place(c, place_id):
        row = c.execute("SELECT * FROM places WHERE id=?", (place_id,)).fetchone()
        if not row:
            raise DataError("找不到這個選項，可能已經被刪除")
        return row

    def _path(self, c, row) -> list[str]:
        """選項的完整路徑，例：['日本', '九州', '福岡']。"""
        out = [row["name"]]
        while row["parent_id"]:
            row = self._place(c, row["parent_id"])
            out.insert(0, row["name"])
        return out

    def _check_place(self, c, level, data, skip=None):
        """檢查名稱與上一層，回傳 (名稱, 上一層 ID)。"""
        label, name = PLACE_LABELS[level], option_name(data.get("name"), PLACE_LABELS[level], 100 if level == "prefecture" else 50)
        if level == "region" and name in OLD_REGIONS:
            raise DataError("「全日本」「非日本」已停用，請直接用國家區分")
        parent = None
        if level != "country":
            up = PLACE[PLACE.index(level) - 1]
            if not str(data.get("parent_id") or "").isdigit():
                raise DataError(f"請選擇「{label}」所屬的{PLACE_LABELS[up]}")
            row = self._place(c, int(data["parent_id"]))
            if row["level"] != up:
                raise DataError(f"「{label}」必須屬於一個{PLACE_LABELS[up]}")
            parent = row["id"]
        twin = c.execute("SELECT id FROM places WHERE COALESCE(parent_id,0)=? AND name=?", (parent or 0, name)).fetchone()
        if twin and twin[0] != skip:
            raise DataError(f"已經有同名的{label}「{name}」")
        return name, parent

    def _place_name(self, c, row) -> str:
        return f"{PLACE_LABELS[row['level']]}：{'／'.join(self._path(c, row))}"

    def add_place(self, level: str, data: dict, by: str) -> dict:
        if level not in PLACE:
            raise DataError("選項的種類不正確")
        with self.tx() as c:
            name, parent = self._check_place(c, level, data)
            row = self._place(c, c.execute("INSERT INTO places(level,name,parent_id) VALUES(?,?,?)", (level, name, parent)).lastrowid)
            self._event(c, "option", 0, self._place_name(c, row), by, "新增", {})
            return dict(row)

    def update_place(self, place_id: int, data: dict, by: str) -> dict:
        """改名或改關聯；用到這個選項的旅遊資訊、tips 與提案一起更新。回傳 {updated: 筆數}。"""
        with self.tx() as c:
            row = self._place(c, place_id)
            old = self._path(c, row)
            name, parent = self._check_place(c, row["level"], {"name": row["name"], "parent_id": row["parent_id"], **data}, place_id)
            c.execute("UPDATE places SET name=?,parent_id=? WHERE id=?", (name, parent, place_id))
            new = self._path(c, self._place(c, place_id))
            updated = self._move_records(c, old, new)
            if old != new:
                self._event(c, "option", 0, self._place_name(c, self._place(c, place_id)), by, "修改", {"選項": ["／".join(old), "／".join(new)], **self._also(updated)})
            return {"updated": updated}

    @staticmethod
    def _also(updated: int) -> dict:
        """異動紀錄裡，一起更新的筆數。"""
        return {"一起更新": [None, f"{updated} 筆資料"]} if updated else {}

    def delete_place(self, place_id: int, by: str, to: dict | None = None) -> dict:
        """刪除選項與底下的選項。旅遊資訊一定要有國家、地區、縣市，所以用到的資料要改成 to（另一組完整的選項）。

        tips 與提案不一定有縣市：原本填到哪一層，就改到哪一層；沒有給 to 時，這一層與下層改成空白。"""
        with self._connect() as c:
            old = self._path(c, self._place(c, place_id))
            used, spots = self._count_records(c, old), self._count_records(c, old, ("spots",))
            to = [tidy(to.get(f)) for f in PLACE] if to else None
            if to:
                need_place(dict(zip(PLACE, to)))
                if to[2] not in self._tree(c).get(to[0], {}).get(to[1], ()):
                    raise DataError("找不到要改成的國家、地區、縣市")
                if to[:len(old)] == old:
                    raise DataError("要改成的選項也會一起刪除，請選擇其他的")
            elif spots:
                raise DataError(f"有 {spots} 筆旅遊資訊使用「{old[-1]}」，請先選擇要改成哪個國家、地區、縣市")
        if used:
            self.backup(f"before-delete-{datetime.now():%Y%m%d-%H%M%S}")
        with self.tx() as c:
            title = self._place_name(c, self._place(c, place_id))
            updated = 0
            if to:
                where = " AND ".join(f"{f}=?" for f in PLACE[:len(old)])
                updated = c.execute(f"UPDATE spots SET country=?,region=?,prefecture=? WHERE {where}", (*to, *old)).rowcount
                for table in ("tips", "proposals"):
                    for r in c.execute(f"SELECT DISTINCT country,region,prefecture FROM {table} WHERE {where}", old).fetchall():
                        full = [x for x in r if x]
                        updated += self._move_records(c, full, to[:len(full)], (table,), exact=True)
            else:
                updated = self._move_records(c, old, old[:-1])
            c.execute("DELETE FROM places WHERE id=?", (place_id,))
            self._event(c, "option", 0, title, by, "刪除", {**({"資料改成": [None, "／".join(to)]} if to else {}), **self._also(updated)})
        return {"updated": updated}

    @staticmethod
    def _count_records(c, path, tables=TABLES) -> int:
        where = " AND ".join(f"{f}=?" for f in PLACE[:len(path)])
        return sum(c.execute(f"SELECT COUNT(*) FROM {t} WHERE {where}", path).fetchone()[0] for t in tables)

    @staticmethod
    def _move_records(c, old: list[str], new: list[str], tables=TABLES, exact=False) -> int:
        """把路徑是 old 的資料改成 new；new 比較短時，少掉的那層與下層清空。exact：不含填到更下層的資料。"""
        if old == new:
            return 0
        fields = PLACE[:len(old)] if len(new) == len(old) else PLACE
        values = [*new, *[""] * (len(fields) - len(new))]
        sql = f"SET {','.join(f'{f}=?' for f in fields)} WHERE {' AND '.join(f'{f}=?' for f in (PLACE if exact else PLACE[:len(old)]))}"
        match = [*old, *[""] * (3 - len(old))] if exact else old
        return sum(c.execute(f"UPDATE {t} {sql}", (*values, *match)).rowcount for t in tables)

    @staticmethod
    def _tag(c, tag_id):
        row = c.execute("SELECT * FROM tags WHERE id=?", (tag_id,)).fetchone()
        if not row:
            raise DataError("找不到這個標籤，可能已經被刪除")
        return row

    def _own_tag(self, c, tag_id):
        """可以改名、整併、刪除的標籤；固定的標籤會擋下。"""
        row = self._tag(c, tag_id)
        if row["name"] in FIXED_TAGS[row["kind"]]:
            raise DataError(f"「{row['name']}」是固定的標籤，只能改顏色，不能改名、整併或刪除")
        return row

    @staticmethod
    def _check_tag(c, kind, name, skip=None) -> str:
        name = option_name(name, "標籤名稱")
        if re.search(r"[、,，]", name):
            raise DataError("標籤名稱不能包含「、」或逗號")
        twin = c.execute("SELECT id FROM tags WHERE kind=? AND name=?", (kind, name)).fetchone()
        if twin and twin[0] != skip:
            raise DataError(f"已經有同名的標籤「{name}」")
        return name

    def add_tag(self, kind: str, name, by: str, color="") -> dict:
        if kind not in TAG_KINDS:
            raise DataError("標籤的種類不正確")
        with self.tx() as c:
            name = self._check_tag(c, kind, name)
            self._keep_tags(c, kind, [name])
            c.execute("UPDATE tags SET color=? WHERE kind=? AND name=?", (clean_color(color), kind, name))
            self._event(c, "option", 0, f"標籤：{name}（{TAG_KINDS[kind]}）", by, "新增", {})
            return dict(c.execute("SELECT id,name,look,color FROM tags WHERE kind=? AND name=?", (kind, name)).fetchone())

    def update_tag(self, tag_id: int, data: dict, by: str) -> dict:
        """改名或改顏色（data 的 name、color，沒有給的維持原值）。固定的標籤只能改顏色。"""
        with self.tx() as c:
            row = self._tag(c, tag_id)
            name, color = data.get("name", row["name"]), clean_color(data.get("color", row["color"]))
            if name != row["name"]:
                self._own_tag(c, tag_id)
                name = self._check_tag(c, row["kind"], name, tag_id)
            c.execute("UPDATE tags SET name=?,color=? WHERE id=?", (name, color, tag_id))
            updated = self._swap_tag(c, row["kind"], row["name"], name)
            detail = {k: [a, b] for k, a, b in (("標籤名稱", row["name"], name), ("顏色", row["color"] or "預設", color or "預設")) if a != b}
            if detail:
                self._event(c, "option", 0, f"標籤：{name}（{TAG_KINDS[row['kind']]}）", by, "修改", {**detail, **self._also(updated)})
            return {"updated": updated}

    def delete_tag(self, tag_id: int, by: str, into: int | None = None) -> dict:
        """刪除標籤，並從用到的資料上拿掉。給 into（另一個標籤的 ID）就是整併：用到的資料改用那個標籤。"""
        with self._connect() as c:
            row = self._own_tag(c, tag_id)
            to = self._tag(c, into) if into is not None else None
            if to and (to["kind"] != row["kind"] or into == tag_id):
                raise DataError("只能整併到同一區的其他標籤")
            used = any(row["name"] in json.loads(r[0]) for table, col in TAG_USE[row["kind"]] for r in c.execute(f"SELECT {col} FROM {table}"))
        if used:
            self.backup(f"before-delete-{datetime.now():%Y%m%d-%H%M%S}")
        with self.tx() as c:
            self._tag(c, tag_id)
            if to and row["look"] and not self._tag(c, into)["look"]:              # 沒有圖示的，接手原本的圖示；沒有自己選過顏色的，顏色也一起接手
                c.execute("UPDATE tags SET look=?,color=CASE color WHEN '' THEN ? ELSE color END WHERE id=?", (row["look"], row["color"], into))
            c.execute("DELETE FROM tags WHERE id=?", (tag_id,))
            updated = self._swap_tag(c, row["kind"], row["name"], to and to["name"])
            self._event(c, "option", 0, f"標籤：{row['name']}（{TAG_KINDS[row['kind']]}）", by, "整併" if to else "刪除", {**({"併入": [None, to["name"]]} if to else {}), **self._also(updated)})
            return {"updated": updated}

    @staticmethod
    def _swap_tag(c, kind, old, new) -> int:
        n = 0
        for table, col in TAG_USE[kind]:
            for r in c.execute(f"SELECT id,{col} FROM {table}").fetchall():
                tags = json.loads(r[col])
                if old in tags and old != new:
                    tags = list(dict.fromkeys(new if t == old else t for t in tags if new is not None or t != old))
                    n += c.execute(f"UPDATE {table} SET {col}=? WHERE id=?", (json.dumps(tags, ensure_ascii=False), r["id"])).rowcount
        return n

    # ---------- 旅遊資訊 ----------
    @staticmethod
    def _spot(row) -> dict:
        d = dict(row)
        for f in LISTS:
            if f in d:
                d[f] = json.loads(d[f])
        for label in OLD_LABEL.values():
            d.pop(label, None)
        return d

    def spots(self) -> list[dict]:
        with self._connect() as c:
            return [self._spot(r) for r in c.execute("SELECT * FROM spots ORDER BY id")]

    def spot(self, spot_id: int, c=None) -> dict:
        if c is None:
            with self._connect() as own:
                return self.spot(spot_id, own)
        row = c.execute("SELECT * FROM spots WHERE id=?", (spot_id,)).fetchone()
        if not row:
            raise DataError(f"找不到 ID {spot_id} 的旅遊資訊")
        return self._spot(row)

    def add_spot(self, data: dict, by: str, c=None, spot_id: int | None = None, loose: bool = False) -> dict:
        """loose：允許缺少國家、地區、縣市（還原舊備份、帶入彙整 HTML 時，之後再由使用者補上）。"""
        if c is None:
            with self.tx() as own:
                return self.add_spot(data, by, own, spot_id, loose)
        s, t = settle_place(clean_spot(data), self._tree(c), set(data)), now()
        if not loose:
            need_place(s)
        self._keep_options(c, "spots", s, s["tags"], by)
        cols = list(SPOT_LABELS)
        vals = [json.dumps(s[f], ensure_ascii=False) if f in ("tags", "sources") else s[f] for f in cols]
        cur = c.execute(f"INSERT INTO spots(id,{','.join(cols)},created_at,updated_at,updated_by) "
                        f"VALUES(?,{','.join('?' * len(cols))},?,?,?)", (spot_id, *vals, t, t, by))
        self._log(c, cur.lastrowid, s["name"], by, "新增", {})
        return self.spot(cur.lastrowid, c)

    def update_spot(self, spot_id: int, data: dict, by: str, c=None, loose: bool = False, base: dict | None = None) -> dict:
        """base：使用者打開表單時看到的內容，用來發現 AI 或其他視窗同時改了同一個欄位（見 check_clash）。"""
        if c is None:
            with self.tx() as own:
                return self.update_spot(spot_id, data, by, own, loose, base)
        old = self.spot(spot_id, c)
        new = clean_spot(data, {f: old[f] for f in SPOT_LABELS})
        if set(PLACE) & set(data):
            settle_place(new, self._tree(c), set(data))
            if not loose:
                need_place(new)
        check_clash(old, new, base, SPOT_LABELS, old["updated_by"], old["updated_at"])
        self._keep_options(c, "spots", new, new["tags"], by)
        diff = {f: [old[f], new[f]] for f in SPOT_LABELS if old[f] != new[f]}
        if diff:
            sets = ",".join(f"{f}=?" for f in diff)
            vals = [json.dumps(new[f], ensure_ascii=False) if f in ("tags", "sources") else new[f] for f in diff]
            c.execute(f"UPDATE spots SET {sets},updated_at=?,updated_by=? WHERE id=?", (*vals, now(), by, spot_id))
            self._log(c, spot_id, new["name"], by, "修改", diff)
        return self.spot(spot_id, c)

    def delete_spot(self, spot_id: int, by: str, c=None) -> dict:
        if c is None:
            with self.tx() as own:
                return self.delete_spot(spot_id, by, own)
        s = self.spot(spot_id, c)
        keep = {f: [s[f], None] for f in SPOT_LABELS if s[f] not in ("", None, [])}
        with self._planning(c, by, *(r[0] for r in c.execute("SELECT project_id FROM project_spots WHERE spot_id=?", (spot_id,)).fetchall())):
            c.execute("DELETE FROM spots WHERE id=?", (spot_id,))
        self._log(c, spot_id, s["name"], by, "刪除", keep)
        return s

    @staticmethod
    def _log(c, item_id, name, by, action, detail, table="changes"):
        """更新紀錄。changes 記旅遊資訊、tip_changes 記旅遊tips，兩張表的欄位順序相同。"""
        c.execute(f"INSERT INTO {table} VALUES(NULL,?,?,?,?,?,?)",
                  (item_id, name, now(), by, action, json.dumps(detail, ensure_ascii=False)))

    def changes(self, spot_id: int | None = None, limit: int = 50) -> list[dict]:
        sql, args = "SELECT * FROM changes", []
        if spot_id is not None:
            sql, args = sql + " WHERE spot_id=?", [spot_id]
        with self._connect() as c:
            rows = c.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()
        return [{**dict(r), "detail": json.loads(r["detail"])} for r in rows]

    def similar(self, data: dict, spots: list[dict] | None = None) -> list[dict]:
        """可能重複的資料：來源網址相同，或名稱與縣市都相同。"""
        spots = self.spots() if spots is None else spots
        urls = {s["url"] for s in clean_sources(data.get("sources")) if not s["url"].startswith("/sources/")}
        name = str(data.get("name") or "").strip().lower()
        pref = str(data.get("prefecture") or "").strip()
        return [s for s in spots if urls & {x["url"] for x in s["sources"]}
                or (name and s["name"].lower() == name and (not pref or s["prefecture"] == pref))]

    # ---------- 旅遊tips ----------
    def tips(self) -> list[dict]:
        with self._connect() as c:
            return [self._spot(r) for r in c.execute("SELECT * FROM tips ORDER BY id")]

    def tip(self, tip_id: int, c=None) -> dict:
        if c is None:
            with self._connect() as own:
                return self.tip(tip_id, own)
        row = c.execute("SELECT * FROM tips WHERE id=?", (tip_id,)).fetchone()
        if not row:
            raise DataError(f"找不到 ID {tip_id} 的旅遊tips")
        return self._spot(row)

    def add_tip(self, data: dict, by: str, c=None, tip_id: int | None = None) -> dict:
        if c is None:
            with self.tx() as own:
                return self.add_tip(data, by, own, tip_id)
        t, at = settle_place(clean_tip(data), self._tree(c), set(data)), now()
        self._keep_options(c, "tips", t, t["tags"], by)
        cols = list(TIP_LABELS)
        vals = [json.dumps(t[f], ensure_ascii=False) if f in ("tags", "sources") else t[f] for f in cols]
        cur = c.execute(f"INSERT INTO tips(id,{','.join(cols)},created_at,updated_at,updated_by) "
                        f"VALUES(?,{','.join('?' * len(cols))},?,?,?)", (tip_id, *vals, at, at, by))
        self._log(c, cur.lastrowid, t["title"], by, "新增", {}, "tip_changes")
        return self.tip(cur.lastrowid, c)

    def update_tip(self, tip_id: int, data: dict, by: str, c=None, base: dict | None = None) -> dict:
        if c is None:
            with self.tx() as own:
                return self.update_tip(tip_id, data, by, own, base)
        old = self.tip(tip_id, c)
        new = clean_tip(data, {f: old[f] for f in TIP_LABELS})
        if set(PLACE) & set(data):
            settle_place(new, self._tree(c), set(data))
        check_clash(old, new, base, TIP_LABELS, old["updated_by"], old["updated_at"])
        self._keep_options(c, "tips", new, new["tags"], by)
        diff = {f: [old[f], new[f]] for f in TIP_LABELS if old[f] != new[f]}
        if diff:
            sets = ",".join(f"{f}=?" for f in diff)
            vals = [json.dumps(new[f], ensure_ascii=False) if f in ("tags", "sources") else new[f] for f in diff]
            c.execute(f"UPDATE tips SET {sets},updated_at=?,updated_by=? WHERE id=?", (*vals, now(), by, tip_id))
            self._log(c, tip_id, new["title"], by, "修改", diff, "tip_changes")
        return self.tip(tip_id, c)

    def delete_tip(self, tip_id: int, by: str, c=None) -> dict:
        if c is None:
            with self.tx() as own:
                return self.delete_tip(tip_id, by, own)
        t = self.tip(tip_id, c)
        with self._planning(c, by, *(r[0] for r in c.execute("SELECT project_id FROM project_tips WHERE tip_id=?", (tip_id,)).fetchall())):
            c.execute("DELETE FROM tips WHERE id=?", (tip_id,))
        self._log(c, tip_id, t["title"], by, "刪除", {f: [t[f], None] for f in TIP_LABELS if t[f] not in ("", [])}, "tip_changes")
        return t

    def tip_changes(self, tip_id: int, limit: int = 50) -> list[dict]:
        with self._connect() as c:
            rows = c.execute("SELECT * FROM tip_changes WHERE tip_id=? ORDER BY id DESC LIMIT ?", (tip_id, limit)).fetchall()
        return [{**dict(r), "detail": json.loads(r["detail"])} for r in rows]

    def similar_tips(self, data: dict, tips: list[dict] | None = None) -> list[dict]:
        """可能重複的 tips：來源網址相同，或標題相同。"""
        urls = {s["url"] for s in clean_sources(data.get("sources")) if not s["url"].startswith("/sources/")}
        title = str(data.get("title") or "").strip().lower()
        return [t for t in (self.tips() if tips is None else tips) if urls & {x["url"] for x in t["sources"]} or (title and t["title"].lower() == title)]

    def put_tips(self, project_id: int, keys: list, by: str | None, c=None) -> int:
        """把 tips 或提案（代號）放進專案的旅遊tips；已經在專案裡的略過。回傳新加入的筆數。"""
        if c is None:
            with self.tx() as own:
                return self.put_tips(project_id, keys, by, own)
        self._need_project(c, project_id)
        added = 0
        with self._planning(c, by, project_id):
            for key in keys:
                if pid := proposal_key(key):
                    self.proposal(pid, c)
                    added += c.execute("INSERT OR IGNORE INTO project_proposals(project_id,proposal_id,as_tip,added_at) VALUES(?,?,1,?)", (project_id, pid, now())).rowcount
                else:
                    self.tip(key, c)
                    added += c.execute("INSERT OR IGNORE INTO project_tips VALUES(?,?,?)", (project_id, key, now())).rowcount
        self._touch(c, project_id)
        return added

    def remove_tip(self, project_id: int, tip_id: int, by: str):
        with self.tx() as c, self._planning(c, by, project_id):
            if not c.execute("DELETE FROM project_tips WHERE project_id=? AND tip_id=?", (project_id, tip_id)).rowcount:
                raise DataError("這則旅遊tips 不在這個專案裡")
            self._touch(c, project_id)

    # ---------- 旅遊成員提案 ----------
    def proposals(self) -> list[dict]:
        with self._connect() as c:
            return [self._spot(r) for r in c.execute("SELECT * FROM proposals ORDER BY id")]

    def proposal(self, proposal_id: int, c=None) -> dict:
        if c is None:
            with self._connect() as own:
                return self.proposal(proposal_id, own)
        row = c.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
        if not row:
            raise DataError(f"找不到 ID {proposal_id} 的旅遊成員提案")
        return self._spot(row)

    def _check_proposal(self, c, p: dict, by: str):
        """提案只引用旅遊資訊與旅遊tips 的標籤，清單裡沒有的不會自動新增；旅遊成員與國家、地區、縣市則和其他資料一樣會加進清單。"""
        for kind, f in (("spots", "tags"), ("tips", "tip_tags")):
            if bad := [t for t in p[f] if t not in self._tag_names(c, kind)]:
                raise DataError(f"「{PROPOSAL_LABELS[f]}」的清單裡沒有「{bad[0]}」，請先到「設定 → 標籤管理」的「{TARGETS[kind][1]}」新增")
        self._keep_options(c, "members", p, p["members"], by)

    def add_proposal(self, data: dict, by: str, c=None, proposal_id: int | None = None) -> dict:
        if c is None:
            with self.tx() as own:
                return self.add_proposal(data, by, own, proposal_id)
        p, at = settle_place(clean_proposal(data), self._tree(c), set(data)), now()
        self._check_proposal(c, p, by)
        cols = list(PROPOSAL_LABELS)
        vals = [json.dumps(p[f], ensure_ascii=False) if f in LISTS else p[f] for f in cols]
        pid = c.execute(f"INSERT INTO proposals(id,{','.join(cols)},created_at,updated_at,updated_by) "
                        f"VALUES(?,{','.join('?' * len(cols))},?,?,?)", (proposal_id, *vals, at, at, by)).lastrowid
        self._event(c, "proposals", pid, p["name"], by, "新增", {})
        return self.proposal(pid, c)

    def update_proposal(self, proposal_id: int, data: dict, by: str, c=None, base: dict | None = None) -> dict:
        if c is None:
            with self.tx() as own:
                return self.update_proposal(proposal_id, data, by, own, base)
        old = self.proposal(proposal_id, c)
        new = clean_proposal(data, old)
        if set(PLACE) & set(data):
            settle_place(new, self._tree(c), set(data))
        check_clash(old, new, base, PROPOSAL_LABELS, old["updated_by"], old["updated_at"])
        self._check_proposal(c, new, by)
        diff = {f: [old[f], new[f]] for f in PROPOSAL_LABELS if old[f] != new[f]}
        if diff:
            sets = ",".join(f"{f}=?" for f in diff)
            vals = [json.dumps(new[f], ensure_ascii=False) if f in LISTS else new[f] for f in diff]
            c.execute(f"UPDATE proposals SET {sets},updated_at=?,updated_by=? WHERE id=?", (*vals, now(), by, proposal_id))
            self._event(c, "proposals", proposal_id, new["name"], by, "修改", diff)
        return self.proposal(proposal_id, c)

    def delete_proposal(self, proposal_id: int, by: str) -> dict:
        with self.tx() as c:
            p = self.proposal(proposal_id, c)
            with self._planning(c, by, *(r[0] for r in c.execute("SELECT project_id FROM project_proposals WHERE proposal_id=?", (proposal_id,)).fetchall())):
                c.execute("DELETE FROM proposals WHERE id=?", (proposal_id,))
            self._event(c, "proposals", proposal_id, p["name"], by, "刪除", {f: [p[f], None] for f in PROPOSAL_LABELS if p[f] not in ("", None, [])})
        return p

    def proposal_changes(self, proposal_id: int, limit: int = 50) -> list[dict]:
        with self._connect() as c:
            rows = c.execute("SELECT * FROM events WHERE kind='proposals' AND item_id=? ORDER BY id DESC LIMIT ?", (proposal_id, limit)).fetchall()
        return [{**dict(r), "detail": json.loads(r["detail"])} for r in rows]

    def similar_proposals(self, data: dict, proposals: list[dict] | None = None) -> list[dict]:
        """可能重複的提案，判斷方式和旅遊資訊相同。"""
        return self.similar(data, self.proposals() if proposals is None else proposals)

    def similar_target(self, proposal_id: int, kind: str, data: dict, have: list[dict] | None = None) -> list[dict]:
        """提案要新增過去的地方（spots 或 tips）已經有的相似資料：[{id, name, prefecture}]。

        data：新增時補上或修改的欄位。have：那裡目前的所有資料，一次檢查很多筆時先讀好，不必每筆重讀。"""
        p, (col, title) = self.proposal(proposal_id), TARGETS[kind]
        if p[col]:
            raise DataError(f"這筆提案已經新增至「{title}」")
        new = {**proposal_as(p, kind), **data}
        found = self.similar(new, have) if kind == "spots" else self.similar_tips(new, have)
        return [{"id": x["id"], "name": x["name" if kind == "spots" else "title"], "prefecture": x["prefecture"]} for x in found]

    def promote(self, proposal_id: int, kind: str, data: dict, by: str, use: int | None = None, c=None) -> dict:
        """把提案新增至「旅遊資訊瀏覽」（spots）或「旅遊tips」（tips）：複製成一筆，提案會保留並記下是哪一筆。

        data：新增時補上或修改的欄位。use：改用既有的那一筆（ID），不另外新增。"""
        if c is None:
            with self.tx() as own:
                return self.promote(proposal_id, kind, data, by, use, own)
        col, title = TARGETS[kind]
        p = self.proposal(proposal_id, c)
        if p[col]:
            raise DataError(f"這筆提案已經新增至「{title}」")
        if use is not None:
            made = self.spot(use, c) if kind == "spots" else self.tip(use, c)
        else:
            made = (self.add_spot if kind == "spots" else self.add_tip)({**proposal_as(p, kind), **data}, by, c)
        c.execute(f"UPDATE proposals SET {col}=? WHERE id=?", (made["id"], proposal_id))
        self._event(c, "proposals", proposal_id, p["name"], by, f"新增至{title}", {title: [None, made["name" if kind == "spots" else "title"]]})
        return made

    def similar_targets(self, kind: str, items: list[dict]) -> dict[int, list[dict]]:
        """一次檢查多筆提案（格式同 promote_many）：{提案 ID: 相似的資料}。已經決定用既有的（use）或另外新增（force）的不檢查。"""
        have, out = self.spots() if kind == "spots" else self.tips(), {}
        for x in items:
            if not x.get("use") and not x.get("force") and (found := self.similar_target(x["id"], kind, x.get("data") or {}, have)):
                out[x["id"]] = found
        return out

    def promote_many(self, kind: str, items: list[dict], by: str) -> dict:
        """一次新增多筆提案：[{id, use, data}]，意思和 promote 相同。有一筆不能新增，就全部不新增。

        回傳 {added, used, made}；made 是 [[提案 ID, 那一筆的 ID, 是不是新增的]]，復原時用。"""
        made = []
        with self.tx() as c:
            for x in items:
                try:
                    made.append([x["id"], self.promote(x["id"], kind, x.get("data") or {}, by, x.get("use"), c)["id"], not x.get("use")])
                except DataError as e:
                    row = c.execute("SELECT name FROM proposals WHERE id=?", (x["id"],)).fetchone()
                    raise DataError(f"「{row[0]}」：{e}" if row else str(e)) from None
        new = sum(m[2] for m in made)
        return {"added": new, "used": len(made) - new, "made": made}

    def undo_promote(self, kind: str, made: list, by: str):
        """復原剛才的 promote_many：取消關聯，並刪除那時新增的資料。新增後又改過或加入專案的不能復原，全部維持原樣。"""
        col, title = TARGETS[kind]
        table, link = ("spots", "project_spots WHERE spot_id") if kind == "spots" else ("tips", "project_tips WHERE tip_id")
        with self.tx() as c:
            for pid, target, new in made:
                row = c.execute(f"SELECT p.name, t.created_at=t.updated_at AND NOT EXISTS(SELECT 1 FROM {link}=t.id) fresh FROM proposals p JOIN {table} t ON t.id=p.{col} WHERE p.id=? AND t.id=?", (pid, target)).fetchone()
                if not row or (new and not row["fresh"]):
                    raise DataError(f"{'「' + row['name'] + '」' if row else '其中一筆'}新增至「{title}」之後又改過，不能復原")
                self.demote(pid, kind, by, c)
                if new:
                    (self.delete_spot if kind == "spots" else self.delete_tip)(target, by, c)

    def demote(self, proposal_id: int, kind: str, by: str, c=None):
        """取消提案和那一筆資料的關聯，提案回到還沒新增過去的狀態；那一筆會保留。"""
        if c is None:
            with self.tx() as own:
                return self.demote(proposal_id, kind, by, own)
        col, title = TARGETS[kind]
        p = self.proposal(proposal_id, c)
        if not p[col]:
            raise DataError(f"這筆提案沒有新增至「{title}」")
        made = self.spot(p[col], c)["name"] if kind == "spots" else self.tip(p[col], c)["title"]
        c.execute(f"UPDATE proposals SET {col}=NULL WHERE id=?", (proposal_id,))
        self._event(c, "proposals", proposal_id, p["name"], by, "取消關聯", {title: [made, None]})

    # ---------- 旅遊規劃專案 ----------
    def projects(self) -> list[dict]:
        """所有專案。items 是行程（依順序），tips 是旅遊tips 的代號；兩邊都可以放提案。"""
        with self._connect() as c:
            out = [dict(r) for r in c.execute("SELECT * FROM projects ORDER BY start_date='', start_date, id")]
            for p in out:
                p["items"] = [{"key": r["key"], "spot_id": None if (pid := proposal_key(r["key"])) else r["key"], "proposal_id": pid, **{f: r[f] for f in ("day", "seq", "memo", "added_at")}}
                              for r in c.execute(PLAN_ITEMS, (p["id"],))]
                p["tips"] = [r["key"] for r in c.execute(PLAN_TIPS, (p["id"],))]
        return out

    def project(self, project_id: int) -> dict:
        for p in self.projects():
            if p["id"] == project_id:
                return p
        raise DataError(f"找不到 ID {project_id} 的旅遊規劃專案")

    def add_project(self, data: dict, by: str, c=None, project_id: int | None = None) -> int:
        if c is None:
            with self.tx() as own:
                return self.add_project(data, by, own, project_id)
        p, t = clean_project(data), now()
        pid = c.execute("INSERT INTO projects(id,name,start_date,end_date,note,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                        (project_id, p["name"], p["start_date"], p["end_date"], p["note"], t, t)).lastrowid
        self._event(c, "project", pid, p["name"], by, "新增", {})
        return pid

    def update_project(self, project_id: int, data: dict, by: str, c=None, base: dict | None = None):
        if c is None:
            with self.tx() as own:
                return self.update_project(project_id, data, by, own, base)
        old = dict(self._need_project(c, project_id))
        p = clean_project(data, old)
        last = c.execute("SELECT by,at FROM events WHERE kind='project' AND item_id=? ORDER BY id DESC LIMIT 1", (project_id,)).fetchone()
        check_clash(old, p, base, PROJECT_LABELS, *(last or ("", "")))
        diff = {PROJECT_LABELS[f]: [old[f], p[f]] for f in PROJECT_LABELS if old[f] != p[f]}
        if diff:
            c.execute("UPDATE projects SET name=?,start_date=?,end_date=?,note=?,updated_at=? WHERE id=?",
                      (p["name"], p["start_date"], p["end_date"], p["note"], now(), project_id))
            self._event(c, "project", project_id, p["name"], by, "修改", diff)

    def delete_project(self, project_id: int, by: str):
        with self.tx() as c:
            p, plan = self._need_project(c, project_id), self._plan(c, project_id)
            c.execute("DELETE FROM projects WHERE id=?", (project_id,))
            days = {}
            for day, name, memo in plan["spots"].values():
                days.setdefault(self._day(day), []).append(name + (f"（{memo}）" if memo else ""))
            keep = {**{PROJECT_LABELS[f]: p[f] for f in PROJECT_LABELS}, **days, "旅遊tips": list(plan["tips"].values())}
            self._event(c, "project", project_id, p["name"], by, "刪除", {k: [v, None] for k, v in keep.items() if v})

    @staticmethod
    def _need_project(c, project_id):
        row = c.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        if not row:
            raise DataError(f"找不到 ID {project_id} 的旅遊規劃專案")
        return row

    @staticmethod
    def _day(day) -> str:
        return f"第 {day} 天" if day else "未排日期"

    @staticmethod
    def _plan(c, project_id) -> dict:
        """專案目前的安排：{spots: {代號: (第幾天, 名稱, 行程備註)}（依行程順序）, tips: {代號: 標題}}"""
        return {"spots": {r["key"]: (r["day"], r["name"], r["memo"]) for r in c.execute(PLAN_ITEMS, (project_id,))}, "tips": {r["key"]: r["name"] for r in c.execute(PLAN_TIPS, (project_id,))}}

    @contextmanager
    def _planning(self, c, by: str | None, *project_ids):
        """比對專案安排的前後差異，記到異動紀錄。by 是 None 時不記（外層已經在記）。"""
        if by is None or not project_ids:
            yield
            return
        was = {p: self._plan(c, p) for p in project_ids}
        yield
        for pid, a in was.items():
            b, name = self._plan(c, pid), self._need_project(c, pid)["name"]
            for action, x, y in (("加入專案", a, b), ("移出專案", b, a)):         # y 有、x 沒有的
                spots = {i: n + (f"（{self._day(d)}）" if d else "") + (f"（{m}）" if m else "") for i, (d, n, m) in y["spots"].items() if i not in x["spots"]}
                tips = {i: t for i, t in y["tips"].items() if i not in x["tips"]}
                extra = {"景點": [t for i, t in spots.items() if not proposal_key(i)], "旅遊tips": [t for i, t in tips.items() if not proposal_key(i)],
                         "旅遊成員提案": [t for i, t in spots.items() if proposal_key(i)] + [f"{t}（旅遊tips）" for i, t in tips.items() if proposal_key(i)]}
                if any(extra.values()):
                    self._event(c, "project", pid, name, by, action, {k: [None, v] if action == "加入專案" else [v, None] for k, v in extra.items() if v}, True)
            both = [{i: s[i] for i in s if i in a["spots"] and i in b["spots"]} for s in (a["spots"], b["spots"])]
            days = [{}, {}]
            for d, spots in zip(days, both):
                for day, title, _ in spots.values():
                    d.setdefault(day, []).append(title)
            diff = {self._day(k): [days[0].get(k, []), days[1].get(k, [])] for k in sorted({*days[0], *days[1]} - {None}) if days[0].get(k) != days[1].get(k)}
            diff |= {f"行程備註：{n}": [both[0][i][2], m] for i, (_, n, m) in both[1].items() if both[0][i][2] != m}
            if diff:
                self._event(c, "project", pid, name, by, "安排行程", diff, True)

    @staticmethod
    def _next_seq(c, project_id: int, day) -> int:
        return c.execute(f"SELECT COALESCE(MAX(seq),0)+1 FROM ({PLAN_ITEMS}) WHERE day IS ?", (project_id, day)).fetchone()[0]

    def put_items(self, project_id: int, keys: list, by: str | None, day=None, memo: str | None = None, c=None) -> int:
        """把旅遊資訊或提案（代號）排進專案的行程；已經在專案裡的略過。回傳新加入的筆數。"""
        if c is None:
            with self.tx() as own:
                return self.put_items(project_id, keys, by, day, memo, own)
        self._need_project(c, project_id)
        day, added = clean_day(day), 0
        with self._planning(c, by, project_id):
            for key in keys:
                table, col, i = slot(key)
                self.proposal(i, c) if proposal_key(key) else self.spot(i, c)
                added += c.execute(f"INSERT OR IGNORE INTO {table}(project_id,{col},day,seq,memo,added_at) VALUES(?,?,?,?,?,?)",
                                   (project_id, i, day, self._next_seq(c, project_id, day), tidy(memo), now())).rowcount
        self._touch(c, project_id)
        return added

    def update_item(self, project_id: int, key, data: dict, by: str | None, c=None, base: dict | None = None):
        """修改行程裡一筆資料（代號）的天數、順序或行程備註。"""
        if c is None:
            with self.tx() as own:
                return self.update_item(project_id, key, data, by, own, base)
        row = next((r for r in c.execute(PLAN_ITEMS, (project_id,)) if r["key"] == key), None)
        if not row:
            raise DataError("這筆資料不在這個專案的行程裡")
        day = clean_day(data["day"]) if "day" in data else row["day"]
        memo = tidy(data["memo"]) if "memo" in data else row["memo"]
        seq = row["seq"]
        if data.get("seq") not in (None, ""):
            seq = int(float(data["seq"]))
        elif day != row["day"]:
            seq = self._next_seq(c, project_id, day)
        check_clash(dict(row), {"day": day, "memo": memo}, base, {"day": "第幾天", "memo": "行程備註"})
        table, col, i = slot(key)
        with self._planning(c, by, project_id):
            c.execute(f"UPDATE {table} SET day=?,seq=?,memo=? WHERE project_id=? AND {col}=?", (day, seq, memo, project_id, i))
        self._touch(c, project_id)

    def order_items(self, project_id: int, order: list[dict], by: str, was: list | None = None):
        """依清單順序重排：[{key, day}]。was 是使用者畫面上原本的順序，和目前不同代表剛被 AI 或其他視窗改過，不能覆蓋。"""
        with self.tx() as c:
            self._need_project(c, project_id)
            if was is not None and [[i["key"], i["day"]] for i in was] != [[i, s[0]] for i, s in self._plan(c, project_id)["spots"].items()]:
                raise Conflict("行程剛被改過", {"stale": True})
            with self._planning(c, by, project_id):
                for n, it in enumerate(order, 1):
                    table, col, i = slot(it["key"])
                    c.execute(f"UPDATE {table} SET day=?,seq=? WHERE project_id=? AND {col}=?", (clean_day(it.get("day")), n, project_id, i))
            self._touch(c, project_id)

    def remove_item(self, project_id: int, key, by: str):
        """把旅遊資訊或提案（代號）移出專案；提案不論放在行程或旅遊tips 都用這個。"""
        table, col, i = slot(key)
        with self.tx() as c, self._planning(c, by, project_id):
            if not c.execute(f"DELETE FROM {table} WHERE project_id=? AND {col}=?", (project_id, i)).rowcount:
                raise DataError("這筆資料不在這個專案裡")
            self._touch(c, project_id)

    def remove_many(self, project_id: int, keys: list, tip_ids: list[int], by: str) -> dict[str, list]:
        """一次移出多筆：keys 是旅遊資訊或提案的代號，tip_ids 是旅遊tips。已經不在專案裡的略過。

        回傳移出的內容 {資料表: [[rowid, 各欄位…]]}，交給 restore_many 就能復原。"""
        out = {}
        with self.tx() as c:
            self._need_project(c, project_id)
            with self._planning(c, by, project_id):
                for table, col, i in [*(slot(k) for k in keys), *(("project_tips", "tip_id", i) for i in tip_ids)]:
                    row = c.execute(f"SELECT rowid,{','.join(PLAN_ROWS[table][1])} FROM {table} WHERE project_id=? AND {col}=?", (project_id, i)).fetchone()
                    if row:
                        out.setdefault(table, []).append(list(row))
                        c.execute(f"DELETE FROM {table} WHERE project_id=? AND {col}=?", (project_id, i))
            self._touch(c, project_id)
        return out

    def restore_many(self, project_id: int, rows: dict[str, list], by: str) -> int:
        """復原 remove_many。這段時間又加回專案、或資料已經刪除的略過。回傳復原的筆數。"""
        n = 0
        with self.tx() as c:
            self._need_project(c, project_id)
            with self._planning(c, by, project_id):
                for table, (source, cols) in PLAN_ROWS.items():
                    for rowid, *values in rows.get(table, []):
                        row = dict(zip(cols, values, strict=True))
                        row |= {cols[0]: int(row[cols[0]]), "added_at": str(row["added_at"])[:19]} | ({"as_tip": int(bool(row["as_tip"]))} if "as_tip" in row else {})
                        if "day" in row:
                            row |= {"day": clean_day(row["day"]), "seq": int(row["seq"]), "memo": tidy(row["memo"])}
                        if not c.execute(f"SELECT 1 FROM {source} WHERE id=?", (row[cols[0]],)).fetchone():
                            continue
                        free = not c.execute(f"SELECT 1 FROM {table} WHERE rowid=?", (int(rowid),)).fetchone()          # 旅遊tips 依 rowid 排列，沿用原本的才會回到原位
                        n += c.execute(f"INSERT OR IGNORE INTO {table}(rowid,project_id,{','.join(cols)}) VALUES(?,?,{','.join('?' * len(cols))})", (int(rowid) if free else None, project_id, *row.values())).rowcount
            self._touch(c, project_id)
        return n

    @staticmethod
    def _touch(c, project_id):
        c.execute("UPDATE projects SET updated_at=? WHERE id=?", (now(), project_id))

    # ---------- 異動紀錄 ----------
    def _event(self, c, kind: str, item_id: int, name: str, by: str, action: str, detail: dict, merge: bool = False):
        """記一筆異動（旅遊資訊與 tips 用 _log）。detail：{項目: [原本, 之後]}，新增或移除的一側是 None。

        merge：同一人對同一個專案連續做同樣的事時，併到上一筆，保留最早的「原本」與最新的「之後」。"""
        at = datetime.now()
        if merge:
            last = c.execute("SELECT * FROM events WHERE kind=? AND item_id=? ORDER BY id DESC LIMIT 1", (kind, item_id)).fetchone()
            if last and last["by"] == by and last["action"] == action and last["at"] >= f"{at - timedelta(minutes=MERGE_MINUTES):%Y-%m-%d %H:%M:%S}":
                both = json.loads(last["detail"])
                for k, (a, b) in detail.items():
                    if k not in both:
                        both[k] = [a, b]
                    elif a is None or b is None:                       # 加入或移出：清單接在一起
                        both[k] = [x if y is None else [*x, *y] for x, y in zip(both[k], (a, b))]
                    else:
                        both[k][1] = b
                both = {k: v for k, v in both.items() if v[0] != v[1]}
                if both:
                    c.execute("UPDATE events SET at=?,name=?,detail=? WHERE id=?", (now(), name, json.dumps(both, ensure_ascii=False), last["id"]))
                else:                                                  # 又改回原樣
                    c.execute("DELETE FROM events WHERE id=?", (last["id"],))
                return
        c.execute("INSERT INTO events(kind,item_id,name,at,by,action,detail) VALUES(?,?,?,?,?,?,?)",
                  (kind, item_id, name, now(), by, action, json.dumps(detail, ensure_ascii=False)))

    def user(self) -> str:
        """使用這台電腦的人，異動紀錄會用這個名字。"""
        with self._connect() as c:
            row = c.execute("SELECT value FROM meta WHERE key='user'").fetchone()
        return row[0] if row else DEFAULT_NAME

    def set_user(self, name) -> str:
        name = clean_name(name)
        with self.tx() as c:
            c.execute("DELETE FROM meta WHERE key='user'")
            if name and name != DEFAULT_NAME:
                c.execute("INSERT INTO meta VALUES('user',?)", (name,))
        return name or DEFAULT_NAME

    def creators(self) -> dict[str, dict[int, str]]:
        """每筆資料由誰建立：{spots: {ID: 名字}, tips: …, proposals: …, projects: …}。沒有紀錄的不列。"""
        with self._connect() as c:
            own = lambda kind: dict(tuple(r) for r in c.execute("SELECT item_id,by FROM events WHERE kind=? AND action='新增' ORDER BY id", (kind,)))
            return {"spots": dict(tuple(r) for r in c.execute("SELECT spot_id,by FROM changes WHERE action='新增' AND spot_id ORDER BY id")),
                    "tips": dict(tuple(r) for r in c.execute("SELECT tip_id,by FROM tip_changes WHERE action='新增' AND tip_id ORDER BY id")),
                    "proposals": own("proposals"), "projects": own("project")}

    def editors(self) -> dict[int, str]:
        """每個專案最後由誰更新。"""
        with self._connect() as c:
            return dict(tuple(r) for r in c.execute("SELECT item_id,by FROM events WHERE kind='project' ORDER BY id"))

    LOG = ("SELECT 'spots' kind,'spots' src,id,spot_id item,spot_name name,at,by,action{0} FROM changes "
           "UNION ALL SELECT 'tips','tips',id,tip_id,tip_title,at,by,action{0} FROM tip_changes "
           "UNION ALL SELECT kind,'events',id,item_id,name,at,by,action{0} FROM events")

    def last_change(self) -> dict | None:
        with self._connect() as c:
            row = c.execute(f"SELECT name,by,action,src FROM ({self.LOG.format('')}) ORDER BY at DESC,src='events' DESC,id DESC LIMIT 1").fetchone()
        return {k: row[k] for k in ("name", "by", "action")} if row else None

    def log(self, q="", by="", kind="", action="", start="", end="", project: int | None = None, offset: int = 0, limit: int = 60) -> dict:
        """查詢異動紀錄，新的在前。同一人短時間內連續改很多筆旅遊資訊、tips 或提案（AI 更新、匯入）收成一組，offset、limit 以組計算。"""
        where, args = [], []
        for sql, v in (("by=?", by), ("kind=?", kind), ("action=?", action), ("at>=?", start), ("at<?", end and f"{end} 24")):
            if v:
                where.append(sql)
                args.append(v)
        if project is not None:
            where.append("kind='project' AND item=?")
            args.append(project)
        words = str(q or "").lower().replace("臺", "台").split()
        with self._connect() as c:
            rows = c.execute(f"SELECT * FROM ({self.LOG.format(',detail' if words else '')}){' WHERE ' + ' AND '.join(where) if where else ''} ORDER BY at DESC,src='events' DESC,id DESC", args).fetchall()
            if words:
                rows = [r for r in rows if all(w in f"{r['name']} {r['detail']}".lower().replace("臺", "台") for w in words)]
            groups, ends = [], []                                  # ends：每組最早的時間，用來判斷下一筆是不是接著的
            for r in rows:
                g = groups[-1] if groups else None
                if g and r["kind"] in TABLES and (r["kind"], r["by"], r["action"]) == (g[0]["kind"], g[0]["by"], g[0]["action"]) and (
                        datetime.fromisoformat(ends[-1]) - datetime.fromisoformat(r["at"])).total_seconds() <= 120:
                    g.append(r)
                    ends[-1] = r["at"]
                else:
                    groups.append([r])
                    ends.append(r["at"])
            groups = [x for g in groups for x in ([g] if len(g) > 3 else [[r] for r in g])]      # 只有幾筆時分開列，比較清楚
            out = []
            for g in groups[offset:offset + limit]:
                item = {k: g[0][k] for k in ("kind", "at", "by", "action")} | {
                    "since": g[-1]["at"], "rows": [{"key": f"{r['src']}/{r['id']}", "item": r["item"], "name": r["name"]} for r in g]}
                if len(g) == 1:
                    item["detail"] = self._detail(c, g[0]["src"], g[0]["id"])
                out.append(item)
            who = "SELECT by,action FROM events WHERE kind='project' AND item_id=?" if project is not None else f"SELECT by,action FROM ({self.LOG.format('')})"
            pairs = c.execute(f"SELECT DISTINCT * FROM ({who})", () if project is None else (project,)).fetchall()
        return {"total": len(rows), "groups": out, "more": len(groups) > offset + limit,
                "users": sorted({r["by"] for r in pairs}), "actions": sorted({r["action"] for r in pairs})}

    @staticmethod
    def _detail(c, src: str, log_id: int) -> dict:
        table = {"spots": "changes", "tips": "tip_changes", "events": "events"}[src]
        row = c.execute(f"SELECT detail FROM {table} WHERE id=?", (log_id,)).fetchone()
        if not row:
            raise DataError("找不到這筆異動紀錄")
        return json.loads(row[0])

    def log_detail(self, src: str, log_id: int) -> dict:
        with self._connect() as c:
            return self._detail(c, src, log_id)
