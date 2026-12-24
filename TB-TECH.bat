@echo off
rem Double-click to start TB TECH. A black window stays open while the app runs: close it to stop.
setlocal
cd /d "%~dp0"
title TB TECH
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY ( where python >nul 2>nul && set "PY=python" )
if not defined PY (
  echo Python 3.10 or newer is not installed.
  echo Install it from https://www.python.org/downloads/  ^(tick "Add python.exe to PATH"^) and double-click again.
  pause & exit /b 1
)
%PY% launcher.py %*
if errorlevel 1 ( echo. & echo Something went wrong. The message above says what. & pause )
