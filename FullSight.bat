@echo off
rem FULL SIGHT - double-click to start.
rem Windows asks "Do you want to allow this app to make changes?": Yes = full sight (admin + packet radar),
rem No = LIMITED mode. The engine has no window of its own - the dashboard is the only window.
rem Close the dashboard (or press its power button) and the engine stops by itself. Problems? See data\engine.log
start "" /min powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0launch.ps1"
