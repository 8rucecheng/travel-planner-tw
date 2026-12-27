#!/usr/bin/env python3
"""把公開地圖資料轉成圖台使用的精簡底圖（只有要更新底圖時才需要執行）。

用法：python tools/build_basemap.py <下載資料夾>

下載資料夾需包含：
    ne/countries.geojson   Natural Earth ne_10m_admin_0_countries（公有領域）
    ne/lakes.geojson       Natural Earth ne_10m_lakes（公有領域）
    jp/muni.topojson       SmartNews japan-topography N03-21 s0010（原始資料：國土數值情報 行政區域）
    n02/n02.zip            國土數值情報 鐵道 N02-23
    n06/n06.zip            國土數值情報 高速道路時系列 N06-23
    w09/w09.zip            國土數值情報 湖沼 W09-05

輸出到 app/static/geo/：world.json、japan.json、rail.json、labels.json
座標編碼：每條線是整數陣列 [x0,y0,dx,dy,…]，乘上 1/SCALE 即為經緯度。
"""
from __future__ import annotations

import json
import math
import struct
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

SCALE = 10000
OUT = Path(__file__).resolve().parent.parent / "app" / "static" / "geo"


def simplify(pts, tol):
    """Douglas–Peucker（非遞迴版）。"""
    n = len(pts)
    if n < 3:
        return pts
    keep = bytearray(n)
    keep[0] = keep[-1] = 1
    stack = [(0, n - 1)]
    t2 = tol * tol
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a][0], pts[a][1]
        dx, dy = pts[b][0] - ax, pts[b][1] - ay
        d2 = dx * dx + dy * dy
        best, at = t2, -1
        for i in range(a + 1, b):
            px, py = pts[i][0] - ax, pts[i][1] - ay
            if d2:
                t = max(0.0, min(1.0, (px * dx + py * dy) / d2))
                ex, ey = px - t * dx, py - t * dy
            else:
                ex, ey = px, py
            e = ex * ex + ey * ey
            if e > best:
                best, at = e, i
        if at >= 0:
            keep[at] = 1
            stack.append((a, at))
            stack.append((at, b))
    return [p for p, k in zip(pts, keep) if k]


def simplify_ring(r, tol):
    """封閉環先從離起點最遠的點切成兩段再簡化，避免整個環塌成一點。"""
    if len(r) < 5:
        return r
    far = max(range(len(r)), key=lambda i: (r[i][0] - r[0][0]) ** 2 + (r[i][1] - r[0][1]) ** 2)
    if far == 0:
        return r
    return simplify(r[: far + 1], tol)[:-1] + simplify(r[far:], tol)


def enc(pts):
    out, px, py = [], 0, 0
    for i, p in enumerate(pts):
        x, y = round(p[0] * SCALE), round(p[1] * SCALE)
        if i and x == px and y == py:
            continue
        out += [x - px, y - py]
        px, py = x, y
    return out


def area(r):
    return abs(sum(r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1] for i in range(len(r) - 1))) / 2


def centroid(r):
    a = cx = cy = 0.0
    x0, y0 = r[0][0], r[0][1]
    for i in range(len(r) - 1):
        x1, y1, x2, y2 = r[i][0] - x0, r[i][1] - y0, r[i + 1][0] - x0, r[i + 1][1] - y0
        c = x1 * y2 - x2 * y1
        a, cx, cy = a + c, cx + (x1 + x2) * c, cy + (y1 + y2) * c
    if abs(a) < 1e-14:
        return x0, y0
    return x0 + cx / (3 * a), y0 + cy / (3 * a)


def stitch(lines):
    """把端點相接的線段接成較長的折線。"""
    ends = defaultdict(list)
    key = lambda p: (round(p[0], 5), round(p[1], 5))
    for i, l in enumerate(lines):
        ends[key(l[0])].append(i)
        ends[key(l[-1])].append(i)
    used, out = set(), []
    for i in range(len(lines)):
        if i in used:
            continue
        used.add(i)
        cur = list(lines[i])
        for _ in range(2):
            while True:
                k = key(cur[-1])
                cand = [j for j in ends[k] if j not in used]
                if len(ends[k]) != 2 or not cand:
                    break
                j = cand[0]
                used.add(j)
                nxt = lines[j] if key(lines[j][0]) == k else lines[j][::-1]
                cur += nxt[1:]
            cur.reverse()
        out.append(cur)
    return out


def dump(name, obj):
    p = OUT / name
    p.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{name}: {p.stat().st_size / 1024:.0f} KB")


# ---------- 世界 ----------
ZH = {
    "Taiwan": "臺灣", "Japan": "日本", "China": "中國", "South Korea": "韓國", "North Korea": "北韓", "Hong Kong": "香港",
    "Macao": "澳門", "Mongolia": "蒙古", "Vietnam": "越南", "Laos": "寮國", "Cambodia": "柬埔寨", "Thailand": "泰國",
    "Myanmar": "緬甸", "Malaysia": "馬來西亞", "Singapore": "新加坡", "Indonesia": "印尼", "Philippines": "菲律賓",
    "Brunei": "汶萊", "Timor-Leste": "東帝汶", "Papua New Guinea": "巴布亞紐幾內亞", "Australia": "澳洲",
    "New Zealand": "紐西蘭", "Fiji": "斐濟", "Palau": "帛琉", "Vanuatu": "萬那杜", "Solomon Is.": "索羅門群島",
    "New Caledonia": "新喀里多尼亞", "India": "印度", "Sri Lanka": "斯里蘭卡", "Maldives": "馬爾地夫", "Nepal": "尼泊爾",
    "Bhutan": "不丹", "Bangladesh": "孟加拉", "Pakistan": "巴基斯坦", "Afghanistan": "阿富汗", "Kazakhstan": "哈薩克",
    "Kyrgyzstan": "吉爾吉斯", "Uzbekistan": "烏茲別克", "Turkmenistan": "土庫曼", "Tajikistan": "塔吉克", "Iran": "伊朗",
    "Iraq": "伊拉克", "Saudi Arabia": "沙烏地阿拉伯", "Yemen": "葉門", "Oman": "阿曼", "United Arab Emirates": "阿聯",
    "Qatar": "卡達", "Kuwait": "科威特", "Bahrain": "巴林", "Israel": "以色列", "Palestine": "巴勒斯坦", "Jordan": "約旦",
    "Lebanon": "黎巴嫩", "Syria": "敘利亞", "Turkey": "土耳其", "Georgia": "喬治亞", "Armenia": "亞美尼亞",
    "Azerbaijan": "亞塞拜然", "Cyprus": "賽普勒斯", "Russia": "俄羅斯", "Ukraine": "烏克蘭", "Belarus": "白俄羅斯",
    "Moldova": "摩爾多瓦", "Poland": "波蘭", "Germany": "德國", "France": "法國", "Spain": "西班牙", "Portugal": "葡萄牙",
    "Italy": "義大利", "Switzerland": "瑞士", "Austria": "奧地利", "Belgium": "比利時", "Netherlands": "荷蘭",
    "Luxembourg": "盧森堡", "Czechia": "捷克", "Slovakia": "斯洛伐克", "Hungary": "匈牙利", "Romania": "羅馬尼亞",
    "Bulgaria": "保加利亞", "Greece": "希臘", "Albania": "阿爾巴尼亞", "Serbia": "塞爾維亞", "Croatia": "克羅埃西亞",
    "Slovenia": "斯洛維尼亞", "Bosnia and Herz.": "波士尼亞與赫塞哥維納", "Montenegro": "蒙特內哥羅", "North Macedonia": "北馬其頓",
    "Kosovo": "科索沃", "Denmark": "丹麥", "Norway": "挪威", "Sweden": "瑞典", "Finland": "芬蘭", "Estonia": "愛沙尼亞",
    "Latvia": "拉脫維亞", "Lithuania": "立陶宛", "United Kingdom": "英國", "Ireland": "愛爾蘭", "Iceland": "冰島",
    "Greenland": "格陵蘭", "Malta": "馬爾他", "Egypt": "埃及", "Libya": "利比亞", "Tunisia": "突尼西亞", "Algeria": "阿爾及利亞",
    "Morocco": "摩洛哥", "Sudan": "蘇丹", "Ethiopia": "衣索比亞", "Kenya": "肯亞", "Tanzania": "坦尚尼亞", "Uganda": "烏干達",
    "Nigeria": "奈及利亞", "South Africa": "南非", "Namibia": "納米比亞", "Botswana": "波札那", "Zimbabwe": "辛巴威",
    "Zambia": "尚比亞", "Mozambique": "莫三比克", "Madagascar": "馬達加斯加", "Angola": "安哥拉", "Dem. Rep. Congo": "剛果民主共和國",
    "United States of America": "美國", "Canada": "加拿大", "Mexico": "墨西哥", "Cuba": "古巴", "Guatemala": "瓜地馬拉",
    "Costa Rica": "哥斯大黎加", "Panama": "巴拿馬", "Colombia": "哥倫比亞", "Venezuela": "委內瑞拉", "Ecuador": "厄瓜多",
    "Peru": "秘魯", "Bolivia": "玻利維亞", "Brazil": "巴西", "Chile": "智利", "Argentina": "阿根廷", "Uruguay": "烏拉圭",
    "Paraguay": "巴拉圭",
}


def build_world(src):
    c = json.loads((src / "ne/countries.geojson").read_text(encoding="utf-8"))
    land, labels = [], []
    for f in c["features"]:
        p, g = f["properties"], f["geometry"]
        if p["NAME"] != "Japan":
            polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
            for poly in polys:
                a = area(poly[0])
                # 小島也要留著（海外景點有好幾個在小島上），越小的島用越細的誤差
                tol = 0.01 if a > 0.5 else 0.004 if a > 0.01 else 0.0015
                rings = [enc(simplify_ring(r, tol)) for r in poly if r is poly[0] or area(r) > 0.001]
                land.append([r for r in rings if len(r) >= 8])
        if p["TYPE"] in ("Sovereign country", "Country", "Sovereignty", "Disputed", "Indeterminate", "Dependency"):
            name = ZH.get(p["NAME"])
            if name:
                labels.append([name, round(p["LABEL_Y"], 3), round(p["LABEL_X"], 3), round(p["MIN_LABEL"], 1)])
    missing = set(ZH) - {f["properties"]["NAME"] for f in c["features"]}
    print("沒有對應到的國名：", missing or "無")
    lakes = []
    for f in json.loads((src / "ne/lakes.geojson").read_text(encoding="utf-8"))["features"]:
        g, p = f["geometry"], f["properties"]
        if not g or p.get("name") == "Biwa Ko":
            continue
        for poly in g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]:
            if area(poly[0]) > 0.0005:
                lakes.append([r for r in (enc(simplify_ring(x, 0.003)) for x in poly) if len(r) >= 8])
    dump("world.json", {"land": [x for x in land if x], "lakes": [x for x in lakes if x]})
    return labels


# ---------- 日本行政界 ----------
def build_japan(src):
    t = json.loads((src / "jp/muni.topojson").read_text(encoding="utf-8"))
    (sx, sy), (tx, ty) = t["transform"]["scale"], t["transform"]["translate"]
    arcs = []
    for a in t["arcs"]:
        x = y = 0
        pts = []
        for d in a:
            x, y = x + d[0], y + d[1]
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)

    def ring(ix):
        out = []
        for i in ix:
            a = arcs[i] if i >= 0 else arcs[~i][::-1]
            out += a[1:] if out else a
        return out

    use = defaultdict(list)      # 弧 → 使用它的 (縣, 市區町村代碼)
    munis = {}
    for g in next(iter(t["objects"].values()))["geometries"]:
        p = g["properties"]
        for poly in ([g["arcs"]] if g["type"] == "Polygon" else g.get("arcs", [])):
            for r in poly:
                for i in r:
                    use[i if i >= 0 else ~i].append((p["N03_001"], p["N03_007"]))
            outer = ring(poly[0])
            a = area(outer)
            code = p["N03_007"]
            if code and (code not in munis or munis[code][0] < a):
                munis[code] = (a, centroid(outer), p)

    pref_edge, muni_edge, by_pref = [], [], defaultdict(list)
    for i, us in use.items():
        prefs = {u[0] for u in us}
        if len(us) == 1 or len(prefs) > 1:
            for pr in prefs:
                by_pref[pr].append(arcs[i])
            if len(prefs) > 1:
                pref_edge.append(arcs[i])
        elif len({u[1] for u in us}) > 1:
            muni_edge.append(arcs[i])

    land, pref_labels = [], []
    for pr, lines in by_pref.items():
        rings = [r for r in stitch(lines) if len(r) > 3]
        rings.sort(key=area, reverse=True)
        cx, cy = centroid(rings[0])
        pref_labels.append([pr, round(cy, 3), round(cx, 3)])
        # 用 evenodd 一次填滿整個縣，內環（少數湖泊、飛地）自然會挖空
        land.append({"n": pr, "r": [enc(r) for r in rings]})

    muni_labels = []
    for code, (a, (cx, cy), p) in munis.items():
        name = p["N03_004"] or p["N03_003"]
        if not name or name == "所属未定地":
            continue
        city = p["N03_003"] if p["N03_004"] and (p["N03_003"] or "").endswith("市") else ""
        kind = 0 if name.endswith("市") else 2 if city else 1
        muni_labels.append([name, round(cy, 3), round(cx, 3), kind, p["N03_001"], city])

    dump("japan.json", {
        "land": land,
        "pref": [enc(l) for l in stitch(pref_edge)],
        "muni": [enc(l) for l in stitch(muni_edge)],
        "lakes": build_lakes(src),
    })
    return pref_labels, muni_labels


def read_shp(blob):
    pos, out = 100, []
    while pos < len(blob):
        _, ln = struct.unpack(">II", blob[pos:pos + 8])
        rec = blob[pos + 8:pos + 8 + ln * 2]
        pos += 8 + ln * 2
        if struct.unpack("<I", rec[:4])[0] == 0:
            out.append([])
            continue
        nparts, npts = struct.unpack("<II", rec[36:44])
        parts = list(struct.unpack(f"<{nparts}I", rec[44:44 + 4 * nparts])) + [npts]
        flat = struct.unpack_from(f"<{npts * 2}d", rec, 44 + 4 * nparts)
        out.append([[(flat[2 * i], flat[2 * i + 1]) for i in range(parts[k], parts[k + 1])] for k in range(nparts)])
    return out


def read_dbf(blob):
    n, head, size = struct.unpack("<IHH", blob[4:12])
    fields, p = [], 32
    while blob[p] != 13:
        fields.append((blob[p:p + 11].split(b"\0")[0].decode(), blob[p + 16]))
        p += 32
    rows = []
    for k in range(n):
        q, row = head + k * size + 1, {}
        for name, w in fields:
            row[name] = blob[q:q + w].decode("cp932", "replace").strip()
            q += w
        rows.append(row)
    return rows


def build_lakes(src):
    z = zipfile.ZipFile(src / "w09/w09.zip")
    get = lambda ext: z.read(next(i for i in z.namelist() if i.endswith(ext)))
    out = []
    for shape, row in zip(read_shp(get(".shp")), read_dbf(get(".dbf"))):
        if not shape:
            continue
        a = area(shape[0])
        tol = 0.0004 if a > 0.01 else 0.00015
        rings = [r for r in (enc(simplify_ring(x, tol)) for x in shape) if len(r) >= 8]
        if rings:
            cx, cy = centroid(max(shape, key=area))
            out.append({"n": row["W09_001"].split("（")[0], "a": round(a * 1e4, 2), "c": [round(cy, 4), round(cx, 4)], "r": rings})
    out.sort(key=lambda l: -l["a"])
    return out


# ---------- 鐵道、車站、高速公路 ----------
def build_rail(src):
    z = zipfile.ZipFile(src / "n02/n02.zip")
    load = lambda zf, n: json.loads(zf.read(n).decode("utf-8-sig"))["features"]
    groups = defaultdict(list)
    for f in load(z, "UTF-8/N02-23_RailroadSection.geojson"):
        p = f["properties"]
        # N02_002 事業者種別：1 新幹線、2 JR 在來線、3 公營、4 民營、5 第三部門
        groups[(int(p["N02_002"]), p["N02_003"])].append(f["geometry"]["coordinates"])
    rail = [{"c": c, "n": n, "l": [enc(simplify(l, 0.00008)) for l in stitch(ls)]} for (c, n), ls in sorted(groups.items())]

    st = defaultdict(list)
    for f in load(z, "UTF-8/N02-23_Station.geojson"):
        p, c = f["properties"], f["geometry"]["coordinates"]
        m = c[len(c) // 2] if len(c) > 2 else ((c[0][0] + c[-1][0]) / 2, (c[0][1] + c[-1][1]) / 2)
        st[(p["N02_005g"], p["N02_005"])].append((m, int(p["N02_002"]), p["N02_003"]))
    stations = []
    for (_, name), rows in st.items():
        x, y = sum(r[0][0] for r in rows) / len(rows), sum(r[0][1] for r in rows) / len(rows)
        lines = sorted({(r[1], r[2]) for r in rows})
        stations.append([name, round(y, 5), round(x, 5), lines[0][0], [l[1] for l in lines]])
    stations.sort(key=lambda s: (s[3] != 1, -len(s[4])))

    z = zipfile.ZipFile(src / "n06/n06.zip")
    roads = defaultdict(list)
    for f in load(z, "UTF-8/N06-23_HighwaySection.geojson"):
        p = f["properties"]
        if p["N06_003"] == 9999:      # 9999＝現行路段
            roads[p["N06_007"]].append(f["geometry"]["coordinates"])
    hwy = [{"n": n, "l": [enc(simplify(l, 0.0002)) for l in stitch(ls)]} for n, ls in sorted(roads.items(), key=lambda x: x[0] or "")]
    dump("rail.json", {"rail": rail, "hwy": hwy})
    return stations


# ---------- 手工整理的山岳與機場 ----------
PEAKS = [
    ("富士山", 35.3606, 138.7274, 3776), ("北岳", 35.6744, 138.2387, 3193), ("奥穂高岳", 36.2892, 137.6480, 3190),
    ("槍ヶ岳", 36.3420, 137.6475, 3180), ("御嶽山", 35.8929, 137.4805, 3067), ("乗鞍岳", 36.1064, 137.5536, 3026),
    ("立山", 36.5758, 137.6197, 3015), ("剱岳", 36.6233, 137.6170, 2999), ("木曽駒ヶ岳", 35.7896, 137.8045, 2956),
    ("白馬岳", 36.7586, 137.7586, 2932), ("赤岳", 35.9709, 138.3700, 2899), ("白山", 36.1550, 136.7714, 2702),
    ("浅間山", 36.4063, 138.5231, 2568), ("男体山", 36.7650, 139.4908, 2486), ("燧ヶ岳", 36.9551, 139.2853, 2356),
    ("大雪山（旭岳）", 43.6636, 142.8542, 2291), ("鳥海山", 39.0993, 140.0489, 2236), ("岩手山", 39.8526, 141.0011, 2038),
    ("月山", 38.5490, 140.0270, 1984), ("石鎚山", 33.7677, 133.1150, 1982), ("宮之浦岳", 30.3361, 130.5043, 1936),
    ("剣山", 33.8536, 134.0942, 1955), ("羊蹄山", 42.8267, 140.8114, 1898), ("蔵王山", 38.1437, 140.4399, 1841),
    ("磐梯山", 37.6010, 140.0722, 1816), ("九重山（中岳）", 33.0858, 131.2489, 1791), ("大山", 35.3711, 133.5461, 1729),
    ("利尻山", 45.1786, 141.2419, 1721), ("霧島山（韓国岳）", 31.9341, 130.8617, 1700), ("羅臼岳", 44.0758, 145.1222, 1661),
    ("岩木山", 40.6558, 140.3031, 1625), ("阿蘇山（高岳）", 32.8843, 131.1039, 1592), ("雲仙岳", 32.7614, 130.2989, 1483),
    ("桜島", 31.5929, 130.6572, 1117), ("箱根山", 35.2335, 139.0208, 1438), ("比叡山", 35.0657, 135.8343, 848),
]
AIRPORTS = [
    ("新千歲機場", 42.7752, 141.6923), ("旭川機場", 43.6708, 142.4475), ("函館機場", 41.7700, 140.8220), ("釧路機場", 43.0410, 144.1930),
    ("女滿別機場", 43.8806, 144.1640), ("青森機場", 40.7347, 140.6910), ("仙台機場", 38.1397, 140.9170), ("秋田機場", 39.6156, 140.2190),
    ("成田機場", 35.7720, 140.3929), ("羽田機場", 35.5494, 139.7798), ("茨城機場", 36.1811, 140.4150), ("靜岡機場", 34.7961, 138.1890),
    ("新潟機場", 37.9559, 139.1210), ("富山機場", 36.6483, 137.1880), ("小松機場", 36.3946, 136.4070), ("中部國際機場", 34.8584, 136.8050),
    ("伊丹機場", 34.7855, 135.4380), ("關西機場", 34.4347, 135.2440), ("神戶機場", 34.6328, 135.2240), ("岡山機場", 34.7569, 133.8550),
    ("廣島機場", 34.4361, 132.9190), ("米子機場", 35.4922, 133.2360), ("高松機場", 34.2142, 134.0160), ("松山機場", 33.8272, 132.7000),
    ("高知機場", 33.5461, 133.6690), ("德島機場", 34.1328, 134.6070), ("福岡機場", 33.5859, 130.4510), ("北九州機場", 33.8459, 131.0350),
    ("長崎機場", 32.9169, 129.9140), ("熊本機場", 32.8373, 130.8550), ("大分機場", 33.4794, 131.7370), ("宮崎機場", 31.8772, 131.4490),
    ("鹿兒島機場", 31.8034, 130.7190), ("那霸機場", 26.1958, 127.6460), ("宮古機場", 24.7828, 125.2950), ("石垣機場", 24.3964, 124.2450),
]


def main():
    src = Path(sys.argv[1])
    OUT.mkdir(parents=True, exist_ok=True)
    countries = build_world(src)
    prefs, munis = build_japan(src)
    stations = build_rail(src)
    dump("labels.json", {"country": countries, "pref": prefs, "muni": munis, "station": stations, "peak": PEAKS, "airport": AIRPORTS})


if __name__ == "__main__":
    main()
