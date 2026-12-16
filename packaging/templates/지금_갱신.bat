@echo off
chcp 65001 >nul
echo Futurem daily update (collect - run - swap - mail). about 40 min. Log in to EP in your usual Edge first.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0app\analysis_pipeline\daily\daily.ps1"
type "%~dp0app\outputs\daily_status.json"
pause
