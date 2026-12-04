@echo off
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d %~dp0
title 小灵 minibot
if not exist ".venv\Scripts\python.exe" (
  echo ============================================
  echo   还没安装依赖（未找到 .venv）
  echo   请先按 README.md 完成三步安装：
  echo     python -m venv .venv
  echo     .venv\Scripts\python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
  echo     .venv\Scripts\python tools\download_models.py
  echo ============================================
  pause & exit /b 1
)
echo ============================================
echo   小灵启动中…… (关掉本窗口或 Ctrl+C = 休眠)
echo ============================================
:: 卡通形象：跟身体一起起（pythonw 无黑窗）；身体休眠它也自动收起
start "" ".venv\Scripts\pythonw.exe" -X utf8 avatar.py
".venv\Scripts\python.exe" -X utf8 -W ignore main.py
pause
