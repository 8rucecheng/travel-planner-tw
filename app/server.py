#!/usr/bin/env python3
"""旅遊規劃工具 — 本地伺服器（只用 Python 標準函式庫，不需要安裝套件）。

    python app/server.py                 # 啟動並開啟瀏覽器
    python app/server.py --no-browser    # 只啟動伺服器
    python app/server.py --port 18780 --db D:/tmp/test.db

資料存在 data/travel.db；每天第一次修改前自動備份到 data/backups/。
"""
from __future__ import annotations

import argparse
import json
import re
import socketserver
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backup  # noqa: E402
import html_export  # noqa: E402
from store import DEFAULT_DB, DEFAULT_NAME, LEVELS, LOG_KINDS, ROOT, Conflict, DataError, Store, proposal_key  # noqa: E402

APP_ID = "travel-planner"
APP_VERSION = 12                   # 網頁需要的功能有變動時加 1，並同步修改 main.js 的 VERSION
HOST, DEFAULT_PORT = "127.0.0.1", 18770
STATIC = Path(__file__).resolve().parent / "static"
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_BODY = 50 * 1024 * 1024

store: Store
plans: dict[str, dict] = {}       # 匯入檢查結果，確認後才寫入


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "TravelPlanner"

    def log_message(self, fmt, *args):
        pass

    # ---------- 回應 ----------
    def send(self, body: bytes, mime: str, status=200, download: str | None = None, extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        if download:
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(download)}")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, data, status=200):
        self.send(json.dumps(data, ensure_ascii=False).encode("utf-8"), MIME[".json"], status)

    def file(self, base: Path, rel: str, extra=None):
        try:
            path = (base / rel).resolve()
            found = path.is_relative_to(base.resolve()) and path.is_file()
        except (OSError, ValueError):          # 網址含有檔名不允許的字元
            found = False
        if not found:
            return self.json({"error": "找不到檔案"}, 404)
        self.send(path.read_bytes(), MIME.get(path.suffix.lower(), "application/octet-stream"), extra=extra)

    # ---------- 分派 ----------
    def do_GET(self):
        self.handle_request("GET")

    do_HEAD = do_GET

    def do_POST(self):
        self.handle_request("POST")

    def do_PUT(self):
        self.handle_request("PUT")

    def do_DELETE(self):
        self.handle_request("DELETE")

    def handle_request(self, method: str):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self.close_connection = True
                return self.json({"error": "檔案太大（上限 50 MB）"}, 413)
            body = self.rfile.read(length) if length else b""
            port = self.server.server_address[1]
            allowed = {f"{h}:{port}" for h in ("127.0.0.1", "localhost")}
            # 只接受本機網址；修改資料另外要求自訂標頭，其他網站無法偽造
            if self.headers.get("Host") not in allowed:
                return self.json({"error": "只能從本機使用"}, 403)
            if method != "GET" and self.headers.get("X-Travel-Planner") != "1":
                return self.json({"error": "拒絕外部網站的要求"}, 403)
            url = urlparse(self.path)
            path, query = unquote(url.path), {k: v[0] for k, v in parse_qs(url.query).items()}
            if path.startswith("/api/"):
                return self.api(method, path[5:], query, body)
            if method != "GET":
                return self.json({"error": "不支援的操作"}, 405)
            if path.startswith("/sources/"):
                # 彙整檔是外來的 HTML：用 sandbox 隔離，不讓它碰到本工具的資料
                return self.file(ROOT / "data" / "sources", path[9:], {
                    "Content-Security-Policy": "sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox"})
            self.file(STATIC, "index.html" if path == "/" else path[1:])
        except Conflict as e:
            self.json({"error": str(e), **e.info}, 409)
        except DataError as e:
            self.json({"error": str(e)}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self.json({"error": "程式發生錯誤，詳細訊息記在 data/server.log"}, 500)

    def api(self, method: str, path: str, q: dict, body: bytes):
        data = {}
        if body and "json" in (self.headers.get("Content-Type") or ""):
            try:
                data = json.loads(body)
            except ValueError:
                raise DataError("資料格式不正確") from None
            if not isinstance(data, dict):
                raise DataError("資料格式不正確")
        route = f"{method} {re.sub(r'(?<=/)[0-9]+', '#', path)}"
        ids = [int(n) for n in re.findall(r"(?<=/)[0-9]+", path)]
        by, base = store.user(), data.pop("base", None)       # by：記在異動紀錄的名字
        base = base if isinstance(base, dict) else None

        match route:
            case "GET ping":
                return self.json({"app": APP_ID, "version": APP_VERSION})
            case "GET revision":
                return self.json({"revision": store.revision(), "last": store.last_change()})
            case "GET data":
                return self.json({"version": APP_VERSION, "revision": store.revision(), "me": {"name": by},
                                  "creators": store.creators(), "editors": store.editors(), "spots": store.spots(), "projects": store.projects(),
                                  "tips": store.tips(), "proposals": store.proposals(), "places": store.places(), "tags": store.tags(), "levels": LEVELS})
            # 旅遊資訊
            case "POST spots":
                if not data.pop("force", False):
                    twins = store.similar(data)
                    if twins:
                        return self.json({"similar": [{"id": t["id"], "name": t["name"], "prefecture": t["prefecture"]} for t in twins]}, 409)
                return self.json(store.add_spot(data, by))
            case "PUT spots/#":
                return self.json(store.update_spot(ids[0], data, by, base=base))
            case "DELETE spots/#":
                store.delete_spot(ids[0], by)
                return self.json({"ok": True})
            case "GET spots/#/changes":
                return self.json({"changes": store.changes(ids[0])})
            # 旅遊tips
            case "POST tips":
                if not data.pop("force", False):
                    twins = store.similar_tips(data)
                    if twins:
                        return self.json({"similar": [{"id": t["id"], "title": t["title"]} for t in twins]}, 409)
                return self.json(store.add_tip(data, by))
            case "PUT tips/#":
                return self.json(store.update_tip(ids[0], data, by, base=base))
            case "DELETE tips/#":
                store.delete_tip(ids[0], by)
                return self.json({"ok": True})
            case "GET tips/#/changes":
                return self.json({"changes": store.tip_changes(ids[0])})
            # 旅遊成員提案
            case "POST proposals":
                if not data.pop("force", False):
                    twins = store.similar_proposals(data)
                    if twins:
                        return self.json({"similar": [{k: t[k] for k in ("id", "name", "prefecture", "members")} for t in twins]}, 409)
                return self.json(store.add_proposal(data, by))
            case "PUT proposals/#":
                return self.json(store.update_proposal(ids[0], data, by, base=base))
            case "DELETE proposals/#":
                store.delete_proposal(ids[0], by)
                return self.json({"ok": True})
            case "GET proposals/#/changes":
                return self.json({"changes": store.proposal_changes(ids[0])})
            case "POST proposals/#/spots" | "POST proposals/#/tips":      # 複製一份到旅遊資訊瀏覽、旅遊tips；use 是改用既有的那一筆
                kind, use, force = path.split("/")[2], data.pop("use", None), data.pop("force", False)
                if not use and not force and (twins := store.similar_target(ids[0], kind, data)):
                    return self.json({"similar": twins}, 409)
                return self.json({"id": store.promote(ids[0], kind, data, by, int(use) if use else None)["id"]})
            case "POST proposals/copy":                                   # 一次複製多筆；check 是只檢查有沒有相似的資料
                kind = data.get("kind")
                if kind not in ("spots", "tips") or not isinstance(data.get("items"), list) or not data["items"]:
                    raise DataError("沒有要新增的提案")
                try:
                    items = [{"id": int(x.pop("id")), "use": int(x.pop("use", None) or 0) or None, "force": bool(x.pop("force", False)), "data": x} for x in map(dict, data["items"])]
                except (KeyError, TypeError, ValueError):
                    raise DataError("資料格式不正確") from None
                similar = store.similar_targets(kind, items)
                if data.get("check") or similar:
                    return self.json({"similar": similar}, 200 if data.get("check") else 409)
                return self.json(store.promote_many(kind, items, by))
            case "POST proposals/uncopy":                                 # 復原剛才的複製，made 是複製時回傳的內容
                try:
                    kind, made = {"spots": "spots", "tips": "tips"}[data["kind"]], [(int(p), int(t), bool(new)) for p, t, new in data["made"]]
                except (KeyError, TypeError, ValueError):
                    raise DataError("資料格式不正確") from None
                store.undo_promote(kind, made, by)
                return self.json({"ok": True})
            case "DELETE proposals/#/spots" | "DELETE proposals/#/tips":
                store.demote(ids[0], path.split("/")[2], by)
                return self.json({"ok": True})
            # 共用選項（國家、地區、縣市）與標籤
            case "POST places":
                return self.json(store.add_place(str(data.get("level")), data, by))
            case "PUT places/#":
                return self.json(store.update_place(ids[0], {k: data[k] for k in ("name", "parent_id") if k in data}, by))
            case "DELETE places/#":
                return self.json(store.delete_place(ids[0], by, data.get("to") if isinstance(data.get("to"), dict) else None))
            case "POST tags":
                return self.json(store.add_tag(str(data.get("kind")), data.get("name"), by, data.get("color")))
            case "PUT tags/#":
                return self.json(store.update_tag(ids[0], {k: data[k] for k in ("name", "color") if k in data}, by))
            case "DELETE tags/#":
                return self.json(store.delete_tag(ids[0], by, int(data["into"]) if str(data.get("into") or "").isdigit() else None))
            # 旅遊規劃專案
            case "POST projects":
                return self.json({"id": store.add_project(data, by)})
            case "PUT projects/#":
                store.update_project(ids[0], data, by, base=base)
                return self.json({"ok": True})
            case "DELETE projects/#":
                store.delete_project(ids[0], by)
                return self.json({"ok": True})
            case "POST projects/#/spots":
                return self.json({"added": store.put_items(ids[0], [int(i) for i in data.get("spot_ids", [])], by, data.get("day"), data.get("memo"))})
            case "PUT projects/#/spots/#":
                store.update_item(ids[0], ids[1], data, by, base=base)
                return self.json({"ok": True})
            case "DELETE projects/#/spots/#":
                store.remove_item(ids[0], ids[1], by)
                return self.json({"ok": True})
            case "POST projects/#/tips":
                return self.json({"added": store.put_tips(ids[0], [int(i) for i in data.get("tip_ids", [])], by)})
            case "DELETE projects/#/tips/#":
                store.remove_tip(ids[0], ids[1], by)
                return self.json({"ok": True})
            case "POST projects/#/proposals":                             # as_tip：放在旅遊tips，不排進行程
                keys = [f"p{int(i)}" for i in data.get("proposal_ids", [])]
                return self.json({"added": store.put_tips(ids[0], keys, by) if data.get("as_tip") else store.put_items(ids[0], keys, by, data.get("day"), data.get("memo"))})
            case "PUT projects/#/proposals/#":
                store.update_item(ids[0], f"p{ids[1]}", data, by, base=base)
                return self.json({"ok": True})
            case "DELETE projects/#/proposals/#":
                store.remove_item(ids[0], f"p{ids[1]}", by)
                return self.json({"ok": True})
            case "POST projects/#/remove":                                # 一次移出多筆；undo 是移出的內容，復原時原樣傳回來
                try:
                    keys, tips = [k if proposal_key(k) else int(k) for k in data.get("items", [])], [int(i) for i in data.get("tips", [])]
                except (TypeError, ValueError):
                    raise DataError("資料格式不正確") from None
                undo = store.remove_many(ids[0], keys, tips, by)
                return self.json({"removed": sum(map(len, undo.values())), "undo": undo})
            case "POST projects/#/restore":
                try:
                    return self.json({"restored": store.restore_many(ids[0], data["undo"], by)})
                except (KeyError, TypeError, ValueError, AttributeError) as e:
                    raise e if isinstance(e, DataError) else DataError("資料格式不正確") from None
            case "PUT projects/#/order":
                store.order_items(ids[0], data.get("order", []), by, data.get("was"))
                return self.json({"ok": True})
            case "GET projects/#/export":
                p = store.project(ids[0])
                name = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", p["name"]).strip(". ") or "旅遊規劃"
                return self.send(html_export.build(store, ids[0]), "text/html; charset=utf-8", download=f"{name}.html")
            # 匯出備份、匯入
            case "GET export":
                return self.send(backup.export_all(store), "application/zip", download=f"旅遊規劃備份-{stamp()}.zip")
            case "GET template":
                return self.send(backup.template_xlsx(), XLSX, download="旅遊規劃匯入範本.xlsx")
            case "POST import/check":
                p = backup.plan(store, body, q.get("mode", "merge"), q.get("skip_similar", "1") == "1")
                key = f"{time.time_ns():x}"
                plans.clear()
                plans[key] = {"plan": p, "revision": store.revision()}
                return self.json({"key": key, **{k: p[k] for k in ("mode", "errors", "warnings", "counts", "current")}, "preview": p["preview"][:500]})
            case "POST import/apply":
                saved = plans.pop(data.get("key", ""), None)
                if not saved or saved["revision"] != store.revision():
                    raise DataError("檢查之後資料又有變動，請重新選擇檔案檢查一次")
                return self.json(backup.apply(store, saved["plan"], by))
            # 異動紀錄
            case "GET log":
                return self.json({**store.log(q.get("q", ""), q.get("by", ""), q.get("kind", ""), q.get("action", ""), q.get("from", ""), q.get("to", ""),
                                              int(q["project"]) if q.get("project", "").isdigit() else None, int(q["offset"]) if q.get("offset", "").isdigit() else 0),
                                  "kinds": LOG_KINDS})
            case "GET log/spots/#" | "GET log/tips/#" | "GET log/events/#":
                return self.json({"detail": store.log_detail(path.split("/")[1], ids[0])})
            case "PUT me":
                return self.json({"name": store.set_user(data.get("name"))})
            # 其他
            case "GET mcp":
                script = str(Path(__file__).resolve().parent / "mcp_server.py")
                exe = re.sub(r"pythonw(\.exe)?$", r"python\1", sys.executable, flags=re.I)
                return self.json({"python": exe, "script": script, "folder": str(ROOT)})
            case "POST shutdown":
                self.json({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return None
        self.json({"error": "找不到這個功能"}, 404)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False       # Windows 上設為 True 會讓兩個程式同時佔用同一個連接埠

    def server_bind(self):            # 略過標準函式庫的電腦名稱查詢，沒有網路時會等很久
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def drop_sharing():
    """「多人共用」已移除：把當時填的名字搬到資料庫，再刪掉它的設定檔（裡面有通行碼）。"""
    old = store.path.parent / "share.json"
    try:
        name = json.loads(old.read_text(encoding="utf-8"))["name"]
        if name and store.user() == DEFAULT_NAME:
            store.set_user(name)
    except FileNotFoundError:
        return
    except (OSError, ValueError, KeyError, TypeError):      # 檔案壞了或名字不能用（DataError 也是 ValueError）：名字維持預設
        pass
    old.unlink(missing_ok=True)


def running(port: int) -> bool:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://{HOST}:{port}/api/ping", timeout=2) as r:
            return json.loads(r.read()).get("app") == APP_ID
    except (OSError, ValueError):
        return False


def main():
    global store
    ap = argparse.ArgumentParser(description="旅遊規劃工具")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    windowless = sys.stderr is None or sys.stdout is None
    if windowless:                                      # pythonw 沒有主控台：訊息寫到記錄檔
        (ROOT / "data").mkdir(exist_ok=True)
        sys.stdout = sys.stderr = open(ROOT / "data" / "server.log", "a", encoding="utf-8", buffering=1)
    else:
        for s in (sys.stdout, sys.stderr):
            s.reconfigure(encoding="utf-8", errors="replace")
    url = f"http://{HOST}:{a.port}/"
    if running(a.port):
        if not a.no_browser:
            webbrowser.open(url)
        return
    store = Store(a.db)
    drop_sharing()
    try:
        httpd = Server((HOST, a.port), Handler)
    except OSError:
        text = f"連接埠 {a.port} 已被其他程式使用，無法啟動旅遊規劃工具。\n請先關閉那個程式，或用 --port 指定其他連接埠。"
        print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {text}")
        if windowless and sys.platform == "win32":      # 沒有視窗可以顯示訊息，改用訊息框
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, text, "旅遊規劃工具", 0x10)
        sys.exit(1)
    print(f"旅遊規劃工具已啟動：{url}")
    if not a.no_browser:
        threading.Timer(0.4, webbrowser.open, (url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
