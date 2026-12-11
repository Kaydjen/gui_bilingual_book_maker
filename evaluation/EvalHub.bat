@echo off
rem Opens the EvalHub page; starts the server first when none is running for this folder.
rem The first run also makes the shortcut EvalHub.lnk next to this file: it starts the same without a console window.
setlocal
cd /d "%~dp0.."
set "PYW=%CD%\.venv-window\Scripts\pythonw.exe"
if not exist "%PYW%" set "PYW=pythonw"
start "" "%PYW%" -m evaluation.core.server
set "LNK=%~dp0EvalHub.lnk"
if not exist "%LNK%" if exist "%CD%\.venv-window\Scripts\pythonw.exe" powershell -NoProfile -NonInteractive -WindowStyle Hidden -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);$s.TargetPath=$env:PYW;$s.Arguments='-m evaluation.core.server';$s.WorkingDirectory=(Get-Location).Path;$s.IconLocation=$env:SystemRoot+'\System32\shell32.dll,13';$s.Description='EvalHub';$s.Save()" >nul 2>nul
endlocal
