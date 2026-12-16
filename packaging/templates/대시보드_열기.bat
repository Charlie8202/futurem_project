@echo off
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-ScheduledTask -TaskName Futurem_Dashboard; Start-Sleep 15; Start-Process http://localhost:8502/"
