@echo off
cd /d "%~dp0"
if not exist mistralko.key (
    set /p KEY=Paste your Mistral API key:
    echo %KEY%>mistralko.key
)
start "" /min python -m mistralko.server
timeout /t 4 /nobreak >nul
start "" http://localhost:8000
