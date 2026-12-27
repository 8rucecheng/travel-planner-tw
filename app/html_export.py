"""把旅遊規劃專案匯出成單一 HTML 檔，傳到手機就能離線查看。

內容分兩層：
1. 靜態層：行程、景點內容、路線示意圖（SVG）都直接寫在 HTML 裡，不靠 JavaScript 也看得到。
   iPhone「檔案」App 的預覽不會執行 JavaScript，這一層確保仍可閱讀。
2. 互動層：瀏覽器能執行 JavaScript 時，示意圖換成可縮放的離線圖台（只帶景點周邊的底圖，控制檔案大小）。
"""
from __future__ import annotations

import json
import math
import re
from datetime import date, timedelta
from functools import lru_cache
from html import escape
from pathlib import Path
from urllib.parse import quote

from store import DataError, Store, now, proposal_as

STATIC = Path(__file__).resolve().parent / "static"
SCALE = 10000
DAY_COLORS = ["#C2362B", "#1F6FB2", "#2C7A57", "#A85D00", "#7450A0", "#0F7C8A", "#A03F78", "#5D6B1E"]   # 與 mapcore.js 相同
GREY = "#5B6470"
WEEK = "一二三四五六日"


@lru_cache(maxsize=1)
def geo() -> dict:
    return {n: json.loads((STATIC / "geo" / f"{n}.json").read_text(encoding="utf-8")) for n in ("world", "japan", "rail", "labels")}


def bbox(a: list[int]):
    """編碼座標（差分整數）的外框。"""
    x = y = 0
    xs, ys = [], []
    for i in range(0, len(a), 2):
        x, y = x + a[i], y + a[i + 1]
        xs.append(x)
        ys.append(y)
    return min(xs), min(ys), max(xs), max(ys)


def decode(a: list[int]):
    x = y = 0
    out = []
    for i in range(0, len(a), 2):
        x, y = x + a[i], y + a[i + 1]
        out.append((x / SCALE, y / SCALE))
    return out


def boxes_around(points, km: float):
    """每個景點周圍的方框（編碼座標），用來挑出附近的底圖。"""
    out = set()
    for lat, lng in points:
        dy = km / 111
        dx = dy / max(0.2, math.cos(math.radians(lat)))
        g = 20                                      # 對齊到 0.05 度，合併幾乎相同的方框
        out.add(tuple(round(v * g) * SCALE // g for v in (lng - dx, lat - dy, lng + dx, lat + dy)))
    return list(out)


def near(b, boxes) -> bool:
    return any(b[2] >= q[0] and b[0] <= q[2] and b[3] >= q[1] and b[1] <= q[3] for q in boxes)


def clip_line(a: list[int], boxes) -> list[list[int]]:
    """只留下線條靠近景點的部分。"""
    out, cur, x, y, prev = [], None, 0, 0, None
    for i in range(0, len(a), 2):
        x, y = x + a[i], y + a[i + 1]
        if prev and near((min(prev[0], x), min(prev[1], y), max(prev[0], x), max(prev[1], y)), boxes):
            if cur is None:
                cur = [prev[0], prev[1]]
            cur += [x - prev[0], y - prev[1]]
        elif cur:
            out.append(cur)
            cur = None
        prev = (x, y)
    return out + ([cur] if cur else [])


def coarse(a: list[int], step: int) -> list[int]:
    """降低精度：略過距離上一點太近的點，用在離景點很遠、只需要輪廓的陸地。"""
    out, x, y, lx, ly = [], 0, 0, 0, 0
    n = len(a)
    for i in range(0, n, 2):
        x, y = x + a[i], y + a[i + 1]
        if i == 0 or i == n - 2 or abs(x - lx) + abs(y - ly) >= step:
            out += [x - lx, y - ly]
            lx, ly = x, y
    return out if len(out) >= 8 else []


def crop(points) -> dict:
    g = geo()
    wide, close = boxes_around(points, 60), boxes_around(points, 25)
    japan = any(24 <= lat <= 46 and 122 <= lng <= 149 for lat, lng in points)
    abroad = any(not (24 <= lat <= 46 and 128.5 <= lng <= 149) and not (24 <= lat <= 31 and 122.5 <= lng <= 132) for lat, lng in points)

    def polys(rings_list, box, step):
        out = []
        for rings in rings_list:
            hit = near(bbox(rings[0]), box)
            r = rings if hit else [x for x in (coarse(r, step) for r in rings[:1]) if x]
            if r and r[0]:
                out.append(r)
        return out

    world = polys(g["world"]["land"], wide if abroad else [], 1500 if abroad else 4000)
    out = {"world": {"land": world, "lakes": [r for r in g["world"]["lakes"] if near(bbox(r[0]), wide)]}}
    labels = g["labels"]
    inside = lambda lat, lng, box: near((lng * SCALE, lat * SCALE, lng * SCALE, lat * SCALE), box)
    lab = {"country": labels["country"], "pref": [], "muni": [], "station": [], "peak": [], "airport": []}
    if japan:
        jp = g["japan"]
        land = []
        for p in jp["land"]:
            rings = [r if near(bbox(r), wide) else coarse(r, 250) for r in p["r"]]
            land.append({"n": p["n"], "r": [r for r in rings if r]})
        out["japan"] = {
            "land": land, "pref": [a if near(bbox(a), wide) else coarse(a, 250) or a for a in jp["pref"]],
            "muni": [c for a in jp["muni"] for c in clip_line(a, wide)],
            "lakes": [k for k in jp["lakes"] if near(bbox(k["r"][0]), wide)],
        }
        rail = []
        for r in g["rail"]["rail"]:
            ls = [c for a in r["l"] for c in ([a] if r["c"] == 1 else clip_line(a, wide))]
            if ls:
                rail.append({"c": r["c"], "n": r["n"], "l": ls})
        out["rail"] = {"rail": rail, "hwy": [{"l": ls} for h in g["rail"]["hwy"] if (ls := [c for a in h["l"] for c in clip_line(a, wide)])]}
        lab["pref"] = labels["pref"]
        lab["muni"] = [m for m in labels["muni"] if inside(m[1], m[2], wide)]
        lab["station"] = [s for s in labels["station"] if s[3] == 1 or inside(s[1], s[2], close)]
        lab["peak"] = [p for p in labels["peak"] if inside(p[1], p[2], wide)]
        lab["airport"] = labels["airport"]
    out["labels"] = lab
    return out


# ---------- 靜態路線示意圖 ----------
def merc(lat: float) -> float:
    return math.degrees(math.log(math.tan(math.pi / 4 + math.radians(max(-85, min(85, lat))) / 2)))


def svg_map(rows, g) -> str:
    pts = [(r["lng"], merc(r["lat"])) for r in rows]
    if not pts:
        return ""
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    span = max(x1 - x0, (y1 - y0) * 1.25, 0.12) * 1.3
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = 720, 540
    k = w / max(span, 0.01)
    k = min(k, h / max((y1 - y0) * 1.3, 0.01))
    left, top = cx - w / k / 2, cy + h / k / 2
    view = (left * SCALE, 0, (left + w / k) * SCALE, 0)

    def path(a, close):
        out, last = [], None
        for lng, lat in decode(a):
            x, y = (lng - left) * k, (top - merc(lat)) * k
            if last and abs(x - last[0]) + abs(y - last[1]) < 1.5:
                continue
            # 離開畫面很遠的點壓到邊緣，避免路徑過大
            last = (max(-900, min(1700, x)), max(-900, min(1500, y)))
            out.append(f"{last[0]:.0f} {last[1]:.0f}")
        return "M" + "L".join(out) + ("Z" if close else "") if len(out) > 1 else ""

    def layer(items, close, attrs):
        ds = "".join(path(a, close) for a in items if (b := bbox(a))[2] >= view[0] and b[0] <= view[2])
        return f'<path d="{ds}" {attrs}/>' if ds else ""

    parts = [f'<svg class="sketch" viewBox="0 0 {w} {h}" role="img" aria-label="路線示意圖"><rect width="{w}" height="{h}" fill="#D3E2E9"/>']
    parts += [layer([r[0] for r in g["world"]["land"]], True, 'fill="#F8F6F0" stroke="#B9BFC2"')]
    if "japan" in g:
        parts += [layer(p["r"], True, 'fill="#FBFAF6" stroke="#8FA3AE" fill-rule="evenodd"') for p in g["japan"]["land"]]
        parts += [layer([x["r"][0] for x in g["japan"]["lakes"]], True, 'fill="#CFE1E8" stroke="#9DB9C6"'),
                  layer(g["japan"]["pref"], False, 'fill="none" stroke="#A2A9B4" stroke-dasharray="7 4"')]
        if span < 6:
            parts.append(layer([a for r in g["rail"]["rail"] if r["c"] <= 2 for a in r["l"]], False, 'fill="none" stroke="#7D8791" stroke-width="1.2"'))
    xy = lambda r: ((r["lng"] - left) * k, (top - merc(r["lat"])) * k)
    for d in sorted({r["day"] for r in rows if r["day"]}):
        line = " ".join(f"{x:.0f},{y:.0f}" for x, y in (xy(r) for r in rows if r["day"] == d))
        parts.append(f'<polyline points="{line}" fill="none" stroke="{color(d)}" stroke-width="3" stroke-dasharray="2 6" stroke-linecap="round"/>')
    for r in rows:
        x, y = xy(r)
        parts.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="13" fill="{color(r["day"])}" stroke="#fff" stroke-width="2"/>'
                     f'<text x="{x:.0f}" y="{y + 5:.0f}" text-anchor="middle" font-size="14" font-weight="700" fill="#fff">{r["n"]}</text>')
    return "".join(parts) + "</svg>"


def color(day) -> str:
    return DAY_COLORS[(day - 1) % len(DAY_COLORS)] if day else GREY


def day_title(project, day) -> str:
    if not day:
        return "未排日期"
    text = f"第 {day} 天"
    if project["start_date"]:
        d = date.fromisoformat(project["start_date"]) + timedelta(days=day - 1)
        text += f"　{d.month}/{d.day}（{WEEK[d.weekday()]}）"
    return text


def script_json(data) -> str:
    """放進 <script> 的 JSON：避免內容裡的 </script> 或 <!-- 提早結束標籤。"""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def build(store: Store, project_id: int) -> bytes:
    project = store.project(project_id)
    if not project["items"] and not project["tips"]:
        raise DataError("這個專案還沒有景點或旅遊tips，請先加入再匯出")
    own = {f"p{p['id']}": p for p in store.proposals()}                    # 直接放進專案的旅遊成員提案
    spots, main, main_tip = {**own, **{s["id"]: s for s in store.spots()}}, store.main_tag("spots"), store.main_tag("tips")
    rows, count = [], {}
    for it in project["items"]:
        s = spots[it["key"]]
        count[it["day"]] = count.get(it["day"], 0) + 1
        label, look = main(s["tags"]) if s["tags"] or it["key"] not in own else (main_tip(s["tip_tags"])[0], "")
        rows.append({**s, "id": it["key"], "label": label, "type": look, "day": it["day"], "plan": it["memo"], "n": count[it["day"]]})
    placed = [r for r in rows if r["lat"] is not None]
    base = crop([(r["lat"], r["lng"]) for r in placed]) if placed else {}
    e = lambda v: escape(str(v or ""))

    days = []
    for d in dict.fromkeys(r["day"] for r in rows):
        cards = []
        for r in (r for r in rows if r["day"] == d):
            where = "・".join(dict.fromkeys(x for x in (r["region"], r["prefecture"], r["country"] if r["country"] != "日本" or not r["region"] else "") if x))
            links = [f'<a href="{e(x["url"])}" target="_blank" rel="noopener noreferrer">{e(x["title"])} ↗</a>' for x in r["sources"] if x["url"].startswith("http")]
            if r["lat"] is not None:
                query = f"{r['lat']},{r['lng']}" if r["geo_level"] == "精確" else (r["name_local"] or r["name"])
                links.append(f'<a href="https://www.google.com/maps/search/?api=1&amp;query={quote(query)}" target="_blank" rel="noopener noreferrer">Google 地圖 ↗</a>')
            pos = "尚未定位" if r["lat"] is None else f"{r['lat']}, {r['lng']}" + (f"（概略位置{'：' + e(r['geo_note']) if r['geo_note'] else ''}）" if r["geo_level"] == "概略" else "")
            info = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in (("說明", e(r["note"])), ("備註", e(r["memo"])), ("座標", pos), ("標籤", e("、".join(dict.fromkeys(r["tags"] + r.get("tip_tags", []))))), ("提出的旅遊成員", e("、".join(r.get("members", []))))) if v)
            show = f'<button type="button" class="see" data-id="{r["id"]}">在地圖上看</button>' if r["lat"] is not None else ""
            cards.append(f'<details class="spot" id="s{r["id"]}"><summary><b class="num">{r["n"]}</b><span><strong>{e(r["name"])}</strong>'
                         + (f'<small lang="ja">{e(r["name_local"])}</small>' if r["name_local"] and r["name_local"] != r["name"] else "")
                         + f'<small>{e("　".join(x for x in (r["label"], where) if x))}</small>' + (f'<em>{e(r["plan"])}</em>' if r["plan"] else "")
                         + f'</span></summary><dl>{info}</dl><p class="links">{show}{"".join(links)}</p></details>')
        days.append(f'<section class="day" style="--c:{color(d)}"><h2>{day_title(project, d)}<small>{len(cards)} 個地點</small></h2>{"".join(cards)}</section>')

    by_tip = {**{k: {**p, **proposal_as(p, "tips")} for k, p in own.items()}, **{t["id"]: t for t in store.tips()}}
    tips = []
    for t in (by_tip[i] for i in project["tips"]):
        links = "".join(f'<a href="{e(x["url"])}" target="_blank" rel="noopener noreferrer">{e(x["title"])} ↗</a>' for x in t["sources"] if x["url"].startswith("http"))
        label = main_tip(t["tags"])[0]
        info = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in (("內容", e(t["content"])), ("備註", e(t["memo"])), ("標籤", e("、".join(t["tags"]))), ("提出的旅遊成員", e("、".join(t.get("members", []))))) if v)
        tips.append(f'<details class="spot"><summary><b class="num">{e((label or "記")[:1])}</b><span><strong>{e(t["title"])}</strong><small>{e("　".join(x for x in (label, "・".join(dict.fromkeys(v for v in (t["region"], t["prefecture"], t["country"] if t["country"] != "日本" or not t["region"] else "") if v))) if x))}</small></span></summary>'
                    f'<dl>{info}</dl><p class="links">{links}</p></details>')
    if tips:
        days.append(f'<section class="day" id="tips" style="--c:{GREY}"><h2>旅遊tips<small>{len(tips)} 則</small></h2>{"".join(tips)}</section>')

    period = f"{project['start_date'].replace('-', '/') or '未定'} ～ {project['end_date'].replace('-', '/') or '未定'}" if project["start_date"] or project["end_date"] else "日期未定"
    data = {"geo": base, "spots": [{k: r[k] for k in ("id", "name", "type", "lat", "lng", "geo_level", "day", "n")} for r in placed]}
    read = lambda p: (STATIC / p).read_text(encoding="utf-8")
    css = re.sub(r"[^;{}]*url\(images/[^)]*\);", "", read("vendor/leaflet/leaflet.css"))      # 匯出檔不能引用外部圖片
    js = "".join(f"<script>{s}</script>" for s in (read("vendor/leaflet/leaflet.js").replace("//# sourceMappingURL=leaflet.js.map", ""), read("js/mapcore.js")))
    parts = {
        "TITLE": e(project["name"]), "PERIOD": e(period), "COUNT": "、".join(x for x in (f"{len(rows)} 個地點" if rows else "", f'<a href="#tips">{len(tips)} 則旅遊tips</a>' if tips else "") if x), "MADE": now()[:16],
        "NOTE": f'<p class="note">{e(project["note"])}</p>' if project["note"] else "",
        "SKETCH": svg_map(placed, base) if placed else "", "DAYS": "".join(days), "CSS": css + read("css/map.css"),
        "SCRIPTS": f'<script type="application/json" id="data">{script_json(data)}</script>{js}',
    }
    return re.sub(r"%([A-Z]+)%", lambda m: parts[m[1]], TEMPLATE).encode("utf-8")


TEMPLATE = """<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="format-detection" content="telephone=no">
<title>%TITLE%</title>
<style>%CSS%
:root { color-scheme:light; }
* { box-sizing:border-box; }
[hidden] { display:none !important; }
body { margin:0; color:#1C2733; background:#F3F6F7; font:16px/1.6 -apple-system,"PingFang TC","Noto Sans TC","Microsoft JhengHei UI",sans-serif; -webkit-text-size-adjust:100%; }
header { padding:calc(18px + env(safe-area-inset-top)) 18px 14px; background:#17324D; color:#fff; }
h1 { margin:0; font-size:23px; line-height:1.35; overflow-wrap:anywhere; }
header p { margin:4px 0 0; color:#D3DEE7; } header a { color:#fff; }
#tips { scroll-margin-top:calc(44vh + 70px); } .nojs #tips { scroll-margin-top:0; }
.note { white-space:pre-wrap; overflow-wrap:anywhere; }
.mapbox { position:sticky; top:0; z-index:5; height:44vh; min-height:240px; background:#D3E2E9; border-bottom:1px solid #C6D2D9; }
.nojs .mapbox { position:static; height:auto; min-height:0; }
.sketch { display:block; width:100%; height:auto; }
#map { position:absolute; inset:0; }
.mbar { position:absolute; right:10px; top:10px; z-index:600; display:flex; gap:8px; }
.mbar button, .days button, .see { min-height:44px; padding:6px 14px; border:0; border-radius:9px; background:#fff; color:#17324D; font:inherit; font-size:15px; box-shadow:0 1px 5px rgba(20,35,50,.28); }
.days { position:sticky; top:44vh; z-index:4; display:flex; gap:8px; padding:10px 14px; overflow-x:auto; background:#F3F6F7; border-bottom:1px solid #DCE3E7; }
.days button { flex:0 0 auto; box-shadow:inset 0 0 0 1px #C3CDD4; }
.days button[aria-pressed=true] { background:var(--c,#17324D); color:#fff; box-shadow:none; }
main { max-width:760px; margin:0 auto; padding:6px 14px calc(30px + env(safe-area-inset-bottom)); }
.day h2 { display:flex; align-items:baseline; gap:10px; margin:20px 2px 8px; font-size:18px; }
.day h2::before { content:""; width:12px; height:12px; border-radius:3px; background:var(--c); align-self:center; }
.day h2 small { margin-left:auto; font-size:14px; font-weight:400; color:#55616D; }
.spot { margin-bottom:9px; border-radius:11px; background:#fff; box-shadow:0 0 0 1px #DCE3E7; scroll-margin-top:calc(44vh + 76px); }
.nojs .spot { scroll-margin-top:10px; }
.spot.on { box-shadow:0 0 0 2px var(--c); }
summary { display:flex; gap:12px; padding:13px 14px; cursor:pointer; list-style:none; }
summary::-webkit-details-marker { display:none; }
summary::after { content:"＋"; margin-left:auto; color:#6E7A85; }
details[open] summary::after { content:"－"; }
summary span { min-width:0; }
.num { flex:0 0 28px; height:28px; display:grid; place-items:center; border-radius:8px; background:var(--c); color:#fff; }
strong { display:block; font-size:17px; line-height:1.4; overflow-wrap:anywhere; }
summary small { display:block; color:#55616D; font-size:14px; }
summary em { display:block; margin-top:4px; font-style:normal; white-space:pre-wrap; overflow-wrap:anywhere; }
dl { margin:0; padding:2px 16px 4px; }
dt { font-size:13.5px; color:#6E7A85; } dd { margin:0 0 9px; white-space:pre-wrap; overflow-wrap:anywhere; }
.links { display:flex; flex-wrap:wrap; gap:8px; margin:0; padding:4px 14px 15px; }
.links a { display:inline-flex; align-items:center; min-height:44px; padding:6px 14px; border-radius:9px; color:#185A92; background:#E6F0F8; text-decoration:none; }
.see { background:#17324D; color:#fff; box-shadow:none; }
.nojs .see, .nojs .days { display:none; }
footer { padding:16px 4px 0; font-size:13px; color:#6E7A85; }
.me { width:18px; height:18px; border-radius:50%; background:#1F6FB2; border:3px solid #fff; box-shadow:0 0 0 1px #1F6FB2, 0 1px 5px rgba(0,0,0,.4); }
@media (min-width:900px) {
  body { display:grid; grid-template-columns:420px 1fr; grid-template-rows:auto auto minmax(0,1fr); height:100vh; overflow:hidden; }
  header, .days, main { grid-column:1; } main { grid-row:3; overflow-y:auto; width:100%; } .days { position:static; }
  .mapbox { grid-column:2; grid-row:1 / 4; position:relative; height:100vh; border:0; } .spot, #tips { scroll-margin-top:12px; }
  body.nojs { display:block; height:auto; overflow:auto; } .nojs .mapbox { max-width:760px; margin:0 auto; }
}
@media print { .mapbox { position:static; } .days, .see, .links { display:none; } }
</style>
</head>
<body class="nojs">
<header><h1>%TITLE%</h1><p>%PERIOD%　共 %COUNT%</p>%NOTE%</header>
<div class="mapbox" id="box">%SKETCH%<div id="map" hidden></div><div class="mbar" id="mbar" hidden><button type="button" id="all">全部</button><button type="button" id="me">我的位置</button></div></div>
<nav class="days" id="days" aria-label="選擇天數"></nav>
<main>%DAYS%
<footer>匯出時間：%MADE%。地圖與行程可離線查看；標有 ↗ 的連結需要網路。路線為直線連接，不是實際道路。<br>底圖：國土數值情報（行政區域・鐵道・高速道路・湖沼，國土交通省）加工、SmartNews SMRI、Natural Earth｜Leaflet</footer></main>
%SCRIPTS%
<script>
(function () {
  'use strict';
  var D = JSON.parse(document.getElementById('data').textContent), TM = window.TravelMap;
  var box = document.getElementById('box'), days = document.getElementById('days');
  if (!D.spots.length) { box.hidden = true; document.body.classList.remove('nojs'); days.hidden = true; return; }
  document.body.classList.remove('nojs');
  var sketch = box.querySelector('.sketch'); if (sketch) sketch.remove();
  document.getElementById('map').hidden = document.getElementById('mbar').hidden = false;
  var atlas = TM.create('map', D.geo, { onPick: function (id) { pick(id, true); } }), map = atlas.map, day = 'all', routes = L.layerGroup().addTo(map);
  function rows() { return D.spots.filter(function (s) { return day === 'all' || (s.day || 0) === day; }); }
  function fit() { map.fitBounds(rows().map(function (s) { return [s.lat, s.lng]; }), { padding: [44, 44], maxZoom: 13 }); }
  function draw() {
    var list = rows(); routes.clearLayers();
    var by = {}; list.forEach(function (s) { if (s.day) (by[s.day] = by[s.day] || []).push([s.lat, s.lng]); });
    Object.keys(by).forEach(function (d) {
      if (by[d].length < 2) return;
      L.polyline(by[d], { color: '#fff', weight: 6, opacity: .85, interactive: false }).addTo(routes);
      L.polyline(by[d], { color: TM.dayColor(+d), weight: 3, dashArray: '1 7', lineCap: 'round', interactive: false }).addTo(routes);
    });
    atlas.spots.set(list.map(function (s) { return Object.assign({}, s, { badge: s.n, color: TM.dayColor(s.day) }); }), { radius: 16 });
  }
  function pick(id, scroll) {
    document.querySelectorAll('.spot.on').forEach(function (e) { e.classList.remove('on'); });
    var el = document.getElementById('s' + id), s = D.spots.find(function (x) { return x.id === id; });
    if (day !== 'all' && (s.day || 0) !== day) setDay('all');
    el.classList.add('on'); atlas.spots.select(id);
    if (scroll) { el.open = true; el.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
    map.setView([s.lat, s.lng], Math.max(map.getZoom(), s.geo_level === '精確' ? 12 : 10));
  }
  function setDay(d) {
    day = d;
    Array.prototype.forEach.call(days.children, function (b) { b.setAttribute('aria-pressed', b.dataset.d === String(d)); });
    draw(); fit();
  }
  var list = ['all']; D.spots.forEach(function (s) { if (list.indexOf(s.day || 0) < 0) list.push(s.day || 0); });
  if (list.length > 2) list.forEach(function (d) {
    var b = document.createElement('button'); b.type = 'button'; b.dataset.d = d; b.textContent = d === 'all' ? '全部' : d ? '第 ' + d + ' 天' : '未排日期';
    if (d && d !== 'all') b.style.setProperty('--c', TM.dayColor(d));
    b.addEventListener('click', function () { setDay(d); }); days.appendChild(b);
  }); else days.hidden = true;
  document.getElementById('all').addEventListener('click', function () { atlas.spots.select(null); setDay('all'); });
  document.addEventListener('click', function (e) { var b = e.target.closest('.see'); if (b) pick(isNaN(b.dataset.id) ? b.dataset.id : +b.dataset.id, false); });
  var me = null;
  document.getElementById('me').addEventListener('click', function () {
    if (!navigator.geolocation) { alert('這個瀏覽器無法取得位置'); return; }
    navigator.geolocation.getCurrentPosition(function (p) {
      var at = [p.coords.latitude, p.coords.longitude];
      if (me) me.setLatLng(at); else me = L.marker(at, { icon: L.divIcon({ className: '', html: '<div class="me"></div>', iconSize: [18, 18] }), interactive: false }).addTo(map);
      map.setView(at, Math.max(map.getZoom(), 13));
    }, function () { alert('無法取得位置。請確認已開啟定位，並允許瀏覽器使用位置；部分手機不允許離線檔案使用定位。'); }, { enableHighAccuracy: true, timeout: 15000 });
  });
  setDay('all');
  addEventListener('resize', function () { map.invalidateSize(); });
})();
</script>
</body>
</html>
"""
