@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 用沒有視窗的 Python（pythonw）啟動，這個命令視窗隨即自動關閉。
rem 停止：在網頁右上角按「關閉」。訊息與錯誤記在 data\server.log。
rem 分享版內附 python 資料夾，優先使用；沒有的話用電腦上安裝的 Python。
if exist "%~dp0python\pythonw.exe" (
    start "" "%~dp0python\pythonw.exe" "%~dp0app\server.py"
    exit /b 0
)
where pythonw >nul 2>nul
if not errorlevel 1 (
    start "" pythonw "%~dp0app\server.py"
    exit /b 0
)
where pyw >nul 2>nul
if not errorlevel 1 (
    start "" pyw -3 "%~dp0app\server.py"
    exit /b 0
)
echo 找不到 Python，無法啟動旅遊規劃工具。
echo 請先安裝 Python 3（https://www.python.org/downloads/），安裝時勾選「Add python.exe to PATH」。
pause
exit /b 1
