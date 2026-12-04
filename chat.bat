@echo off
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d %~dp0
title 小灵-文字终端
".venv\Scripts\python.exe" -X utf8 chat.py %*
pause
