@echo off
REM Builds the Docker image, starts it, runs the end-to-end check against it, then removes the container. Writes docker_log.txt.
cd /d "%~dp0"
set LOG=%~dp0docker_log.txt
set NAME=lexigraph-check
echo LexiGraph AI image check started %DATE% %TIME% > "%LOG%"
docker version --format "engine {{.Server.Version}} {{.Server.Os}}/{{.Server.Arch}}" >> "%LOG%" 2>&1 || goto noengine
echo === build === >> "%LOG%"
docker build --progress=plain -t lexigraph . >> "%LOG%" 2>&1 || goto failed
docker image inspect lexigraph --format "image {{.Id}} {{.Size}} bytes, user {{.Config.User}}" >> "%LOG%" 2>&1
echo === start === >> "%LOG%"
REM No .env is passed, so this run uses the offline engine and sends nothing anywhere.
docker rm -f %NAME% >nul 2>nul
docker run -d --name %NAME% -p 127.0.0.1:8010:8000 lexigraph >> "%LOG%" 2>&1 || goto failed
timeout /t 25 /nobreak >nul
echo === e2e smoke === >> "%LOG%"
".venv\Scripts\python.exe" scripts\e2e_smoke.py http://127.0.0.1:8010 >> "%LOG%" 2>&1
set RESULT=%ERRORLEVEL%
docker inspect %NAME% --format "container {{.State.Status}}, health {{.State.Health.Status}}" >> "%LOG%" 2>&1
if not "%RESULT%"=="0" docker logs --tail 40 %NAME% >> "%LOG%" 2>&1
docker rm -f -v %NAME% >nul 2>nul
if "%RESULT%"=="0" ( echo === IMAGE PASS %TIME% === >> "%LOG%" ) else ( echo === IMAGE FAIL %TIME% === >> "%LOG%" )
exit /b %RESULT%
:noengine
echo === Docker is not running. Start Docker Desktop, then run this again. === >> "%LOG%"
exit /b 1
:failed
echo === IMAGE FAIL %TIME% === >> "%LOG%"
exit /b 1
