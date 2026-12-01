@echo off
rem Opens an administrator window and starts Rise in it, passing on any arguments:
rem     run_rise_admin.bat --monitor --process chrome.exe
rem Rise needs administrator rights to read per-process network traffic (ETW).
rem Windows asks for permission first. The new window stays open afterwards so
rem that the output can be read.
setlocal
set "RISE_DIR=%~dp0."
set "RISE_ARGS=%*"
powershell -NoProfile -Command "Start-Process cmd.exe -Verb RunAs -ArgumentList ('/k cd /d \"' + $env:RISE_DIR + '\" && python rise.py ' + $env:RISE_ARGS)"
