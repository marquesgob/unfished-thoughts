@echo off
setlocal
cd /d "%~dp0"
set "UTH_PY=.venv\Scripts\python.exe"
if not exist "%UTH_PY%" (
    where py >nul 2>nul
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 goto setup_error
)
"%UTH_PY%" -c "import sys; sys.exit(sys.version_info < (3, 12))"
if errorlevel 1 goto version_error
"%UTH_PY%" -c "from importlib.metadata import version; from pathlib import Path; import sys; pins = (line.split('==', 1) for line in Path('requirements.txt').read_text(encoding='utf-8-sig').splitlines() if '==' in line); sys.exit(any(version(name.strip()) != expected.strip() for name, expected in pins))" >nul 2>nul
if errorlevel 1 (
    "%UTH_PY%" -m pip install -r requirements.txt
    if errorlevel 1 goto setup_error
)
"%UTH_PY%" -X utf8 -m tools.editor.server %*
if errorlevel 1 goto setup_error
exit /b 0

:version_error
echo Instale Python 3.12 ou posterior e recrie o ambiente local .venv.
pause
exit /b 1

:setup_error
echo O editor nao iniciou. Confira Python, dependencias e o manual.
pause
exit /b 1

