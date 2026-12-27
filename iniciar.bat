@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [EPHS] Criando ambiente virtual .venv com Python 3.14 via uv...
    where uv >nul 2>nul
    if errorlevel 1 (
        echo [ERRO] uv nao encontrado no PATH. Instale uv ou crie .venv manualmente com requirements.txt.
        pause
        exit /b 1
    )
    uv venv .venv --python 3.14
    if errorlevel 1 (
        echo [ERRO] Falha ao criar .venv.
        pause
        exit /b 1
    )
    uv pip install --python ".venv\Scripts\python.exe" -r requirements.txt
    if errorlevel 1 (
        echo [ERRO] Falha ao instalar dependencias.
        pause
        exit /b 1
    )
)

".venv\Scripts\python.exe" main.py gui
exit /b %ERRORLEVEL%
