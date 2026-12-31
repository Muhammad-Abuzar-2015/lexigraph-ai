@echo off
REM LexiGraph AI one-click setup, test and launch for Windows. Writes everything to run_log.txt.
cd /d "%~dp0"
set LOG=%~dp0run_log.txt
echo LexiGraph AI run started %DATE% %TIME% > "%LOG%"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
echo using: %PY% >> "%LOG%"
%PY% --version >> "%LOG%" 2>&1
if not exist ".venv\Scripts\python.exe" ( %PY% -m venv .venv >> "%LOG%" 2>&1 )
set VPY=%~dp0.venv\Scripts\python.exe
echo === install === >> "%LOG%"
"%VPY%" -m pip install -q -r requirements.txt -r requirements-dev.txt >> "%LOG%" 2>&1
echo === ruff === >> "%LOG%"
"%VPY%" -m ruff check . >> "%LOG%" 2>&1
echo === pytest === >> "%LOG%"
"%VPY%" -m pytest tests -q >> "%LOG%" 2>&1
echo === start server === >> "%LOG%"
REM Stop a LexiGraph server left over from an earlier run of this folder. Nothing else that uses the port is touched.
powershell -NoProfile -Command "$me=(Resolve-Path '.venv\Scripts\python.exe').Path; Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -and $_.CommandLine.Contains($me) -and $_.CommandLine.Trim().EndsWith('main.py') } | ForEach-Object { 'stopping earlier server, process ' + $_.ProcessId; Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >> "%LOG%" 2>&1
start "LexiGraph AI server" /min "%VPY%" main.py
timeout /t 30 /nobreak >nul
echo === e2e smoke === >> "%LOG%"
"%VPY%" scripts\e2e_smoke.py >> "%LOG%" 2>&1
echo === done %TIME% === >> "%LOG%"
start "" http://127.0.0.1:8000
