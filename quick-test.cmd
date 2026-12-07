@echo off
chcp 65001 >nul
setlocal
set "PATH=%USERPROFILE%\.local\bin;%USERPROFILE%\.cargo\bin;%PATH%"
pushd "%~dp0"
if errorlevel 1 goto bad_directory
where uv >nul 2>nul
if errorlevel 1 goto missing_uv
echo.
echo kikitori 快速測試：正在準備選單，第一次可能需要下載 Python。
uv run --no-project --python 3.12 python -X utf8 scripts/quick_test.py
set "QUICK_TEST_EXIT=%ERRORLEVEL%"
echo.
pause
popd
exit /b %QUICK_TEST_EXIT%

:missing_uv
echo.
echo 缺少 uv，還不能準備 Python 測試環境。
echo 安裝說明：https://docs.astral.sh/uv/getting-started/installation/
echo 安裝後重新雙擊本檔；其他工具會由測試選單檢查。
echo 完整說明：QUICK-TEST.md
pause
popd
exit /b 1

:bad_directory
echo 無法開啟 kikitori 專案資料夾。
pause
exit /b 1
