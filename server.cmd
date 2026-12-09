@echo off
rem kikitori 運算主機啟動器（Windows：雙擊）。選單本身在 scripts\server.py。
chcp 65001 >nul
setlocal
set "PATH=%USERPROFILE%\.local\bin;%USERPROFILE%\.cargo\bin;%PATH%"
pushd "%~dp0"
if errorlevel 1 goto bad_directory
where uv >nul 2>nul
if errorlevel 1 goto missing_uv
echo.
echo kikitori 運算主機：正在準備選單，第一次可能需要下載 Python。
uv run --no-project --python 3.12 python -X utf8 scripts/server.py
set "SERVER_EXIT=%ERRORLEVEL%"
echo.
pause
popd
exit /b %SERVER_EXIT%

:missing_uv
echo.
echo 找不到 uv，還不能執行 kikitori。
echo 安裝說明：https://docs.astral.sh/uv/getting-started/installation/
echo 安裝後重新雙擊本檔。
pause
popd
exit /b 1

:bad_directory
echo 無法開啟 kikitori 專案資料夾。
pause
exit /b 1
