# 旅遊規劃工具

離線地圖上的旅遊資訊收集與行程規劃工具：在自己的電腦上執行，用瀏覽器操作。資料只存在自己電腦的 `data` 資料夾，不會上傳到網路。

- **旅遊資訊瀏覽**：把想去的地方放在離線地圖上，用國家、地區、縣市、標籤查詢，並保留資料來源。
- **旅遊tips**：票券、訂房、費用、App 等沒有固定地點的資訊。
- **旅遊成員提案**：記下一起旅遊的人想去哪裡，討論後再決定要不要加入行程。
- **旅遊規劃**：排每天的行程，地圖標出每天的順序；可以匯出一個 HTML 檔，傳到手機離線查看。
- **設定**：標籤與顏色、共用選項、異動紀錄，匯出備份與匯入。
- **MCP**：讓 AI（例如 Claude Code）協助查詢、整理和更新資料。

## 畫面

![旅遊規劃：左側是每天的行程，右側的離線地圖標出每天的順序與路線](docs/screenshots/plan.png)

| 旅遊資訊瀏覽 | 旅遊成員提案 | 旅遊tips |
|:---:|:---:|:---:|
| <img src="docs/screenshots/explore.png" alt="上方是查詢條件，左側是結果列表，右側是離線地圖" width="380"> | <img src="docs/screenshots/proposals.png" alt="每張卡片是一筆提案，標示是誰提的，以及已經加入哪個專案" width="380"> | <img src="docs/screenshots/tips.png" alt="以卡片列出票券、訂房、費用、App 等資訊" width="380"> |

截圖裡的專案、旅遊成員與提案都是虛構的示範資料。

## 開始使用（Windows）

1. 安裝 [Python 3](https://www.python.org/downloads/)（3.10 以上），安裝時勾選「Add python.exe to PATH」。不需要另外安裝任何套件。
2. 下載這個儲存庫（「Code」→「Download ZIP」後解壓縮，或用 `git clone`）。
3. 雙擊 `啟動旅遊規劃工具.bat`，瀏覽器會自動打開 <http://127.0.0.1:18770>。

Mac 或 Linux 在這個資料夾執行 `python3 app/server.py`（沒有實際測試過）。完整說明見 [使用說明.md](使用說明.md)。

## 附的景點資料

`seed/travel.db` 附了日本為主的 857 筆旅遊資訊和 19 則旅遊tips。第一次啟動時會複製成你自己的資料庫 `data/travel.db`，之後的修改都在自己的那一份。想從空白開始，在第一次啟動前刪掉 `seed` 資料夾。

內容整理自公開的 Instagram 貼文與 YouTube 影片，每一筆都附上原始連結；原始貼文與影片的著作權屬於原作者。票價、營業時間和座標可能有誤或已經改變，出發前請以官方網站為準。

## 技術

Python 標準函式庫（`http.server`）＋ SQLite，前端是原生 JavaScript 模組，地圖用 [Leaflet](https://leafletjs.com/)（已附在儲存庫裡），不需要網路。

## 地圖資料

`app/static/geo` 的底圖由 `tools/build_basemap.py` 將下列資料簡化、合併後製作，並非原始資料：

- 國土交通省「国土数値情報（[行政区域](https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2021.html)、[鉄道](https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N02-2023.html)、[高速道路時系列](https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N06-2023.html)、[湖沼](https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-W09-2005.html)）」加工製作。高速道路只使用 2023 年度的現行路段。
- 行政區域使用 [SmartNews 媒體研究所 japan-topography](https://github.com/smartnews-smri/japan-topography) 簡化後的版本。
- 日本以外的國界與湖泊：[Natural Earth](https://www.naturalearthdata.com/)（公有領域）。

## 授權

本專案的程式碼採用 [MIT 授權](LICENSE)：可以自由使用、修改和散布（包括商業用途），只要保留著作權與授權聲明；程式不提供任何擔保。

不在 MIT 授權範圍內的有：Leaflet（[BSD 2-Clause](app/static/vendor/leaflet/LICENSE)）、上面列出的地圖資料（依各自的使用條件），以及 `seed` 裡整理自原始貼文與影片的內容。
