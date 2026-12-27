/* 離線圖台引擎：向量底圖、文字標註、景點標記與群聚。
   主程式與「匯出 HTML」共用這個檔案，所以寫成一般 script（不是 module），對外只有 window.TravelMap。 */
(function () {
  'use strict';
  const SCALE = 10000, RAD = Math.PI / 180, MAX_ZOOM = 16;

  const TYPE = {
    絕景: ['景', '#2C7A57'], 展望夜景: ['夜', '#3A4A8F'], 神社寺廟: ['社', '#B4382A'], 溫泉: ['湯', '#187C8B'],
    住宿: ['宿', '#855628'], 美食: ['食', '#A85D00'], 體驗: ['玩', '#7450A0'], 交通: ['車', '#2565A8'],
    城市: ['街', '#4A6680'], 建築藝術: ['築', '#A03F78'], 懶人包: ['集', '#5B6470'],
    春季適合: ['春', '#AD4A74'], 夏季適合: ['夏', '#3B7A2A'], 秋季適合: ['秋', '#A6501C'], 冬季適合: ['冬', '#3A6EA5'], 去過想再次造訪: ['訪', '#7A6A12'],
  };
  const GREY = '#5B6470', PAINT = {};          // PAINT：沒有圖示的標籤各是什麼顏色
  const typeOf = (t) => TYPE[t] || [(t || '他').slice(0, 1), PAINT[t] || GREY];
  /* 顏色的樣式：底色 --c 與字色 --t。深的底色配白字，亮的配深字，選什麼顏色都看得清楚 */
  const light = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((a, v, i) => a + v * [0.2126, 0.7152, 0.0722][i], 0);
  const paint = (c) => `--c:${c};--t:${1.05 / (light(c) + 0.05) >= 4 ? '#fff' : '#111A22'}`;
  const DAY_COLORS = ['#C2362B', '#1F6FB2', '#2C7A57', '#A85D00', '#7450A0', '#0F7C8A', '#A03F78', '#5D6B1E'];
  const dayColor = (d) => (d ? DAY_COLORS[(d - 1) % DAY_COLORS.length] : GREY);

  // 主程式用深色（<html data-theme="dark">）；匯出的 HTML 沒有這個設定，維持淺色，戶外與列印比較好讀
  const DARK = document.documentElement.dataset.theme === 'dark';
  const STYLE = DARK ? {
    land: '#1C2731', landJp: '#22303C', coast: '#5A7284', country: '#465563', pref: '#6B7D8D', muni: '#33434F',
    lake: '#122230', lakeEdge: '#3F5F73', hwy: '#A67C42', hwyEdge: '#6B4F2A',
    shinkansen: '#6C93C8', jr: '#8996A3', rail: '#8F7AA8', gap: '#22303C',
    halo: 'rgba(14,21,28,.9)', dot: '#17202A', dotJr: '#A9B5C0', dotRail: '#B79FD0',
    text: { country: '#9FADB9', pref: '#93A5B5', muni: '#A5A99F', lake: '#86BEDA', peak: '#CDB88C', airport: '#93C1EE', station: '#DDE5EB' },
  } : {
    land: '#F8F6F0', landJp: '#FBFAF6', coast: '#8FA3AE', country: '#B9BFC2', pref: '#A2A9B4', muni: '#D9D7CF',
    lake: '#CFE1E8', lakeEdge: '#9DB9C6', hwy: '#EDBE84', hwyEdge: '#D19C5B',
    shinkansen: '#33496B', jr: '#6A7480', rail: '#A892BD', gap: '#FFFFFF',
    halo: 'rgba(255,255,255,.92)', dot: '#FFF', dotJr: '#4C5560', dotRail: '#8A6FA3',
    text: { country: '#66727C', pref: '#7B8794', muni: '#7A766C', lake: '#2F6F8C', peak: '#6B5B3A', airport: '#2B5B8F', station: '#2B3440' },
  };
  /* 深色底上的線條與色環要亮一點才看得清楚；淺色時維持原色 */
  const onMap = (hex, mix = 0.4) => (DARK ? '#' + [1, 3, 5].map((i) => { const v = parseInt(hex.slice(i, i + 2), 16); return Math.round(v + (255 - v) * mix).toString(16).padStart(2, '0'); }).join('') : hex);
  const FONT = '"Microsoft JhengHei UI","PingFang TC","Noto Sans TC","Noto Sans CJK TC",sans-serif';

  /* ---------- 座標 ---------- */
  const px = (lng) => (lng + 180) / 360 * 256;
  const py = (lat) => {
    const s = Math.sin(Math.max(-85, Math.min(85, lat)) * RAD);
    return (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * 256;
  };
  function decode(a) {
    const n = a.length / 2, p = new Float64Array(a.length);
    let x = 0, y = 0, x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (let i = 0; i < n; i++) {
      x += a[2 * i]; y += a[2 * i + 1];
      const u = px(x / SCALE), v = py(y / SCALE);
      p[2 * i] = u; p[2 * i + 1] = v;
      if (u < x0) x0 = u; if (u > x1) x1 = u; if (v < y0) y0 = v; if (v > y1) y1 = v;
    }
    return { p, x0, y0, x1, y1 };
  }
  function shape(rings) {
    const r = rings.map(decode);
    return {
      r, x0: Math.min(...r.map((q) => q.x0)), y0: Math.min(...r.map((q) => q.y0)),
      x1: Math.max(...r.map((q) => q.x1)), y1: Math.max(...r.map((q) => q.y1)),
    };
  }
  function distance(a, b) {
    const [p, q] = [a[0] * RAD, b[0] * RAD];
    const h = Math.sin((q - p) / 2) ** 2 + Math.cos(p) * Math.cos(q) * Math.sin((b[1] - a[1]) * RAD / 2) ** 2;
    return 12742 * Math.asin(Math.sqrt(h));
  }
  const km = (d) => (d < 1 ? `${Math.round(d * 100) * 10} 公尺` : d < 100 ? `${d.toFixed(1)} 公里` : `${Math.round(d).toLocaleString()} 公里`);

  /* ---------- 底圖資料 ---------- */
  function prepare(geo) {
    const lines = (a) => (a || []).map(decode);
    const w = geo.world || {}, j = geo.japan || {}, r = geo.rail || {}, l = geo.labels || {};
    return {
      world: (w.land || []).map(shape), worldLakes: (w.lakes || []).map(shape),
      japan: (j.land || []).map((p) => shape(p.r)), pref: lines(j.pref), muni: lines(j.muni),
      lakes: (j.lakes || []).map((k) => Object.assign(shape(k.r), { n: k.n, a: k.a, c: k.c })),
      rail: (r.rail || []).flatMap((g) => g.l.map((a) => Object.assign(decode(a), { c: g.c }))),
      hwy: (r.hwy || []).flatMap((g) => g.l.map(decode)),
      labels: { country: [], pref: [], muni: [], station: [], peak: [], airport: [], ...l },
    };
  }

  /* ---------- 向量底圖（畫成圖磚） ---------- */
  const BaseLayer = L.GridLayer.extend({
    options: { tileSize: 256, minZoom: 2, maxZoom: MAX_ZOOM, updateWhenZooming: false, keepBuffer: 3 },
    initialize(data, show, options) { L.setOptions(this, options); this.data = data; this.show = show; },
    createTile(coords) {
      const size = 256, ratio = Math.min(window.devicePixelRatio || 1, 2);
      const canvas = L.DomUtil.create('canvas', 'leaflet-tile');
      canvas.width = canvas.height = size * ratio;
      canvas.style.width = canvas.style.height = size + 'px';
      const g = canvas.getContext('2d');
      g.scale(ratio, ratio);
      this.draw(g, coords.x, coords.y, coords.z, size);
      return canvas;
    },
    draw(g, tx, ty, z, size) {
      const k = 2 ** z, d = this.data, S = STYLE, show = this.show;
      const world = 256;                                   // 世界地圖左右循環：把圖磚移回主世界
      const wrap = Math.floor(tx * size / (k * world));
      const ox = tx * size - wrap * k * world, oy = ty * size, pad = 6 / k;
      const x0 = ox / k - pad, y0 = oy / k - pad, x1 = (ox + size) / k + pad, y1 = (oy + size) / k + pad;
      const hit = (f) => f.x1 >= x0 && f.x0 <= x1 && f.y1 >= y0 && f.y0 <= y1;
      const trace = (f, close) => {
        const p = f.p, n = p.length;
        let lx = p[0] * k - ox, ly = p[1] * k - oy;
        g.moveTo(lx, ly);
        for (let i = 2; i < n; i += 2) {
          const x = p[i] * k - ox, y = p[i + 1] * k - oy;
          if (i < n - 2 && Math.abs(x - lx) < 0.6 && Math.abs(y - ly) < 0.6) continue;
          g.lineTo(x, y); lx = x; ly = y;
        }
        if (close) g.closePath();
      };
      const polys = (list, fill, stroke, width) => {
        g.beginPath();
        let any = false;
        for (const f of list) if (hit(f)) { any = true; for (const r of f.r) if (hit(r)) trace(r, true); }
        if (!any) return;
        if (fill) { g.fillStyle = fill; g.fill('evenodd'); }
        if (stroke) { g.strokeStyle = stroke; g.lineWidth = width; g.stroke(); }
      };
      const lines = (list, stroke, width, dash) => {
        g.beginPath();
        let any = false;
        for (const f of list) if (hit(f)) { any = true; trace(f); }
        if (!any) return;
        g.setLineDash(dash || []); g.strokeStyle = stroke; g.lineWidth = width; g.stroke(); g.setLineDash([]);
      };
      g.lineJoin = 'round'; g.lineCap = 'butt';
      // 各國分開填色，相鄰國界重疊處才不會被 evenodd 挖空
      for (const f of d.world) if (hit(f)) polys([f], S.land, S.country, 0.8);
      polys(d.worldLakes, S.lake, S.lakeEdge, 0.6);
      for (const f of d.japan) if (hit(f)) polys([f], S.landJp, S.coast, z < 7 ? 0.7 : 1);
      if (show.lakes && z >= 7) polys(d.lakes, S.lake, S.lakeEdge, 0.8);
      if (show.muni && z >= 9) lines(d.muni, S.muni, z < 11 ? 0.8 : 1.1);
      if (show.pref && z >= 5) {
        lines(d.pref, S.landJp, z < 8 ? 1.4 : 2.4);
        lines(d.pref, S.pref, z < 8 ? 0.8 : 1.3, z < 8 ? null : [7, 3, 1.5, 3]);
      }
      if (show.hwy && z >= 7) {
        if (z >= 10) lines(d.hwy, S.hwyEdge, z < 12 ? 3 : 4.6);
        lines(d.hwy, S.hwy, z < 9 ? 1 : z < 10 ? 1.6 : z < 12 ? 2 : 3.2);
      }
      if (show.rail && z >= 6) {
        const cls = (a) => d.rail.filter((r) => a.includes(r.c) && hit(r));
        if (z >= 9) lines(cls([3, 4, 5]), S.rail, z < 11 ? 0.9 : 1.6);
        if (z >= 8) {
          const jr = cls([2]);
          lines(jr, S.jr, z < 10 ? 1 : z < 12 ? 2 : 3);
          if (z >= 10) lines(jr, S.gap, z < 12 ? 1 : 1.6, [6, 6]);        // JR 線的黑白相間畫法
        }
        const s = cls([1]);
        lines(s, S.shinkansen, z < 8 ? 1.4 : z < 11 ? 2.6 : 4);
        if (z >= 9) lines(s, S.gap, z < 11 ? 1.1 : 2, [10, 8]);
      }
    },
  });

  /* ---------- 文字標註（整個畫面一起排，避免互相重疊） ---------- */
  const LabelLayer = L.Layer.extend({
    initialize(data, show) {
      this.data = data; this.show = show; this.obstacles = () => [];
      const at = (list, f) => list.map((r) => { const o = f(r); o.x = px(o.lng); o.y = py(o.lat); return o; });
      const l = data.labels;
      this.items = [
        ...at(l.country, (r) => ({ t: r[0], lat: r[1], lng: r[2], kind: 'country', from: Math.max(2, Math.round(r[3])), to: r[0] === '日本' ? 5 : 7 })),
        ...at(l.pref, (r) => ({ t: r[0], lat: r[1], lng: r[2], kind: 'pref', from: 6, to: 9 })),
        ...at(l.airport, (r) => ({ t: '✈︎ ' + r[0], lat: r[1], lng: r[2], kind: 'airport', from: 9, to: 99 })),
        ...at(l.peak, (r) => ({ t: '▲ ' + r[0], more: ' ' + r[3], lat: r[1], lng: r[2], kind: 'peak', from: r[3] >= 3000 ? 8 : 9, to: 99 })),
        ...at(data.lakes.filter((k) => k.n), (k) => ({ t: k.n, lat: k.c[0], lng: k.c[1], kind: 'lake', from: k.a > 40 ? 7 : k.a > 5 ? 9 : k.a > 1 ? 11 : k.a > 0.2 ? 12 : 13, to: 99 })),
        ...at(l.station.filter((r) => r[3] === 1), (r) => ({ t: r[0], lat: r[1], lng: r[2], kind: 'station', c: 1, from: 9, to: 99 })),
        ...at(l.muni.filter((r) => r[3] === 0), (r) => ({ t: r[0], lat: r[1], lng: r[2], kind: 'muni', from: 9, to: 13 })),
        ...at(l.station.filter((r) => r[3] !== 1), (r) => ({ t: r[0], lat: r[1], lng: r[2], kind: 'station', c: r[3], from: r[4].length > 2 ? 11 : r[4].length > 1 ? 12 : 13, to: 99 })),
        ...at(l.muni.filter((r) => r[3] !== 0), (r) => ({ t: r[0], lat: r[1], lng: r[2], kind: 'muni', from: 11, to: 13 })),
      ];
    },
    onAdd(map) {
      if (!map.getPane('labels')) { map.createPane('labels').style.zIndex = 350; map.getPane('labels').style.pointerEvents = 'none'; }
      this.canvas = L.DomUtil.create('canvas', '', map.getPane('labels'));
      map.on('moveend zoomend resize', this.redraw, this).on('zoomstart', this.hide, this);
      this.redraw();
    },
    onRemove(map) {
      map.off('moveend zoomend resize', this.redraw, this).off('zoomstart', this.hide, this);
      this.canvas.remove();
    },
    hide() { this.canvas.style.opacity = 0; },
    redraw() {
      const map = this._map;
      if (!map) return;
      const size = map.getSize(), m = 160, ratio = Math.min(window.devicePixelRatio || 1, 2);
      const w = size.x + 2 * m, h = size.y + 2 * m, c = this.canvas;
      if (c.width !== w * ratio || c.height !== h * ratio) { c.width = w * ratio; c.height = h * ratio; c.style.width = w + 'px'; c.style.height = h + 'px'; }
      L.DomUtil.setPosition(c, map.containerPointToLayerPoint([-m, -m]));
      c.style.opacity = 1;
      const g = c.getContext('2d'), z = Math.round(map.getZoom()), k = 2 ** map.getZoom(), o = map.getPixelBounds().min;
      g.setTransform(ratio, 0, 0, ratio, 0, 0);
      g.clearRect(0, 0, w, h);
      g.textBaseline = 'middle'; g.lineJoin = 'round';
      const boxes = this.obstacles().map((b) => [b[0] + m, b[1] + m, b[2] + m, b[3] + m]);
      const free = (b) => !boxes.some((q) => b[0] < q[2] && b[2] > q[0] && b[1] < q[3] && b[3] > q[1]);
      const LOOK = {
        country: `600 12px ${FONT}`, pref: `700 ${z > 7 ? 15 : 12}px ${FONT}`, muni: `400 12px ${FONT}`,
        lake: `italic 400 12px ${FONT}`, peak: `400 12px ${FONT}`, airport: `400 12px ${FONT}`, station: `500 12px ${FONT}`,
      };
      const show = this.show;
      for (const it of this.items) {
        if (z < it.from || z > it.to) continue;
        if ((it.kind === 'station' && !show.rail) || (it.kind === 'lake' && !show.lakes) || (it.kind === 'muni' && !show.muni) || (it.kind === 'pref' && !show.pref)) continue;
        const x = it.x * k - o.x + m, y = it.y * k - o.y + m;
        if (x < 0 || y < 0 || x > w || y > h) continue;
        g.font = LOOK[it.kind];
        const text = it.more && z >= 10 ? it.t + it.more : it.t;
        const tw = g.measureText(text).width, dot = it.kind === 'station';
        if (dot) {
          g.fillStyle = STYLE.dot; g.strokeStyle = it.c === 1 ? STYLE.shinkansen : it.c === 2 ? STYLE.dotJr : STYLE.dotRail; g.lineWidth = 1.6;
          g.beginPath(); g.arc(x, y, it.c === 1 ? 4 : 3, 0, 7); g.fill(); g.stroke();
        }
        // 車站先試右側，放不下再試左、上、下
        const spots = dot ? [[x + 7, y], [x - tw - 7, y], [x - tw / 2, y - 12], [x - tw / 2, y + 12]] : [[x - tw / 2, y]];
        for (const [lx, ly] of spots) {
          const b = [lx - 3, ly - 8, lx + tw + 3, ly + 8];
          if (!free(b)) continue;
          boxes.push(b);
          g.strokeStyle = STYLE.halo; g.lineWidth = 3.2; g.strokeText(text, lx, ly);
          g.fillStyle = STYLE.text[it.kind]; g.fillText(text, lx, ly);
          break;
        }
      }
    },
  });

  /* ---------- 景點標記與群聚 ---------- */
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  class SpotLayer {
    constructor(map, onPick) {
      this.map = map; this.onPick = onPick; this.spots = []; this.selected = null; this.radius = 32;
      this.group = L.layerGroup().addTo(map); this.markers = new Map(); this.boxes = [];
      map.on('zoomend', () => this.render());
    }
    /* spots：[{id, name, type, lat, lng, geo_level, badge?, color?}]，badge 用於行程順序編號 */
    set(spots, { radius = 32 } = {}) {
      this.spots = spots.filter((s) => s.lat != null); this.radius = radius; this.render();
    }
    select(id) { this.selected = id; this.render(); }
    render() {
      const z = this.map.getZoom(), k = 2 ** z, radius = z >= 15 ? 6 : this.radius;
      this.group.clearLayers(); this.markers.clear(); this.boxes = [];
      const cells = new Map(), groups = [];
      for (const s of this.spots) {
        const x = px(s.lng) * k, y = py(s.lat) * k, cx = Math.floor(x / radius), cy = Math.floor(y / radius);
        let into = null;
        if (s.id !== this.selected) {
          for (let i = -1; i <= 1 && !into; i++) for (let j = -1; j <= 1 && !into; j++) {
            for (const q of cells.get(`${cx + i},${cy + j}`) || []) if (Math.hypot(q.x - x, q.y - y) < radius) { into = q; break; }
          }
        }
        if (into) { into.list.push(s); continue; }
        const q = { x, y, lat: s.lat, lng: s.lng, list: [s] };
        groups.push(q);
        if (s.id !== this.selected) { const key = `${cx},${cy}`; if (!cells.has(key)) cells.set(key, []); cells.get(key).push(q); }
      }
      // 第二輪：圓圈本身仍會互相壓到的群再合併一次（以重心位置計算）
      if (radius > 20) {
        const mid = (q) => { const n = q.list.length; q.mx = q.list.reduce((a, s) => a + px(s.lng), 0) / n * k; q.my = q.list.reduce((a, s) => a + py(s.lat), 0) / n * k; q.size = n > 49 ? 25 : n > 9 ? 21 : n > 1 ? 17 : 14; };
        groups.forEach(mid);
        for (let i = 0; i < groups.length; i++) for (let j = i + 1; j < groups.length; j++) {
          const a = groups[i], b = groups[j];
          if (a.list[0].id === this.selected || b.list[0].id === this.selected) continue;
          if (Math.hypot(a.mx - b.mx, a.my - b.my) < a.size + b.size - 2) { a.list.push(...b.list); mid(a); groups.splice(j, 1); j = i; }
        }
      }
      for (const q of groups) (q.list.length > 1 ? this.addCluster(q) : this.addPin(q.list[0], q));
      if (this.onRender) this.onRender();
    }
    addPin(s, q) {
      const [glyph, color] = typeOf(s.type), on = s.id === this.selected;
      const cls = `tm-pin${s.geo_level === '概略' ? ' rough' : ''}${on ? ' on' : ''}`;
      const m = L.marker([s.lat, s.lng], {
        icon: L.divIcon({ className: 'tm-icon', html: `<span class="${cls}" style="${paint(s.color || color)}"><b>${esc(s.badge ?? glyph)}</b></span>`, iconSize: [28, 34], iconAnchor: [14, 33] }),
        title: '', alt: s.name, keyboard: true, zIndexOffset: on ? 1000 : 0,
      }).bindTooltip(esc(s.name) + (s.geo_level === '概略' ? '<small>（概略位置）</small>' : ''), { direction: 'top', offset: [0, -32], className: 'tm-tip' });
      m.on('click', () => this.onPick(s.id));
      m.addTo(this.group); this.markers.set(s.id, m); this.boxes.push([q.x, q.y, 14, 33, 2]);
    }
    addCluster(q) {
      const n = q.list.length, count = {};
      for (const s of q.list) { const c = s.color || typeOf(s.type)[1]; count[c] = (count[c] || 0) + 1; }
      let at = 0;
      const ring = Object.entries(count).sort((a, b) => b[1] - a[1]).map(([c, v]) => { const from = at; at += v / n * 360; return `${onMap(c, 0.25)} ${from}deg ${at}deg`; }).join(',');
      const size = n < 10 ? 34 : n < 50 ? 42 : 50;
      const lat = q.list.reduce((a, s) => a + s.lat, 0) / n, lng = q.list.reduce((a, s) => a + s.lng, 0) / n;
      const m = L.marker([lat, lng], {
        icon: L.divIcon({ className: 'tm-icon', html: `<span class="tm-cluster" style="background:conic-gradient(${ring})"><b>${n}</b></span>`, iconSize: [size, size] }),
        alt: `${n} 筆旅遊資訊`,
      });
      m.on('click', () => {
        const b = L.latLngBounds(q.list.map((s) => [s.lat, s.lng])), z = this.map.getBoundsZoom(b, false, [50, 50]);
        if (this.map.getZoom() >= 15 || b.getNorthEast().distanceTo(b.getSouthWest()) < 60) this.list(q.list, [lat, lng]);
        else this.map.flyToBounds(b, { padding: [60, 60], maxZoom: Math.max(z, this.map.getZoom() + 1), duration: 0.5 });
      });
      m.addTo(this.group); this.boxes.push([px(lng) * 2 ** this.map.getZoom(), py(lat) * 2 ** this.map.getZoom(), size / 2, size / 2, size / 2]);
    }
    list(spots, at) {
      const box = L.DomUtil.create('div', 'tm-list');
      box.innerHTML = `<p>這個位置有 ${spots.length} 筆</p>` + spots.map((s, i) => `<button type="button" data-i="${i}"><i style="${paint(s.color || typeOf(s.type)[1])}">${esc(s.badge ?? typeOf(s.type)[0])}</i>${esc(s.name)}</button>`).join('');
      box.addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) { this.map.closePopup(); this.onPick(spots[b.dataset.i].id); } });
      L.popup({ className: 'tm-popup', minWidth: 220, maxHeight: 280 }).setLatLng(at).setContent(box).openOn(this.map);
    }
    obstacles() {
      const o = this.map.getPixelBounds().min;
      return this.boxes.map(([x, y, half, up, down]) => [x - o.x - half, y - o.y - up, x - o.x + half, y - o.y + down]);
    }
  }

  /* ---------- 建立地圖 ---------- */
  function create(el, geo, { onPick, show = {}, ...options } = {}) {
    const data = prepare(geo);
    const layers = { pref: true, muni: true, lakes: true, rail: true, hwy: true, ...show };
    const map = L.map(el, { zoomControl: false, attributionControl: false, minZoom: 2, maxZoom: MAX_ZOOM, worldCopyJump: true, zoomSnap: 1, ...options });
    map.setView([36.6, 137.6], 5);
    const base = new BaseLayer(data, layers).addTo(map), labels = new LabelLayer(data, layers).addTo(map);
    const spots = new SpotLayer(map, onPick || (() => {}));
    labels.obstacles = () => spots.obstacles();
    spots.onRender = () => labels.redraw();
    return {
      map, spots, layers, data,
      toggle(name, on) { layers[name] = on; base.redraw(); labels.redraw(); },
      nearestStations(lat, lng, n = 2) {
        const near = data.labels.station.filter((s) => Math.abs(s[1] - lat) < 0.5 && Math.abs(s[2] - lng) < 0.6);
        return near.map((s) => ({ name: s[0], lines: s[4], d: distance([lat, lng], [s[1], s[2]]) })).sort((a, b) => a.d - b.d).slice(0, n);
      },
    };
  }

  window.TravelMap = { create, TYPE, PAINT, GREY, typeOf, paint, dayColor, onMap, distance, km, esc, MAX_ZOOM };
})();
