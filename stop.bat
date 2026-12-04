@echo off
chcp 65001 >nul
cd /d %~dp0
title 停止小灵
if not exist state\minibot.pid (
  echo 没有找到运行中的小灵。
  pause & exit /b
)
echo 正在优雅停车（大脑要先写告别日志，最多等 60 秒）...
type nul > state\minibot_stop
set /p PID=<state\minibot.pid
timeout /t 60 /nobreak >nul
tasklist /FI "PID eq %PID%" 2>nul | find "%PID%" >nul && (
  echo 优雅退出超时，强制结束（有极小概率需要重启电脑恢复音频）。
  taskkill /F /T /PID %PID%
)
del state\minibot.pid 2>nul
echo 小灵已停止（下次双击 start.bat 唤醒）。
pause
