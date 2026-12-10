@echo off
rem FULL SIGHT - double-click to start.
rem Windows asks "Do you want to allow this app to make changes?": Yes = full sight (admin + packet radar),
rem No = LIMITED mode. The engine has no window of its own: its eye sits in the tray by the clock.
rem Close the dashboard and Full Sight stays in the tray. Stop it with the power button or the eye's menu.
rem Problems? See data\engine.log
start "" /min powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0launch.ps1"
