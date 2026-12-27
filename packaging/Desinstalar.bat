@echo off
setlocal EnableExtensions

set "APP_NAME=EPHS GTA V Replayer"
set "APP_ID=EPHS-GTA5-Replayer"
set "EXE_NAME=EPHS-GTA5-Replayer.exe"
set "INSTALL_DIR=%LOCALAPPDATA%\Programs\%APP_ID%"
set "START_MENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs\%APP_NAME%.lnk"
set "DESKTOP_LNK=%USERPROFILE%\Desktop\%APP_NAME%.lnk"
set "UNINST_KEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\%APP_ID%"

echo [EPHS] Desinstalando %APP_NAME%...

set "KEEP_SESSIONS=S"
if exist "%INSTALL_DIR%\sessions" (
    set /p "KEEP_SESSIONS=Deseja MANTER suas sessoes gravadas? (S/N) [S]: "
)

if exist "%START_MENU%" del /F /Q "%START_MENU%" >nul 2>nul
if exist "%DESKTOP_LNK%" del /F /Q "%DESKTOP_LNK%" >nul 2>nul
reg delete "%UNINST_KEY%" /f >nul 2>nul

if exist "%INSTALL_DIR%\%EXE_NAME%" del /F /Q "%INSTALL_DIR%\%EXE_NAME%" >nul 2>nul
if /I "%KEEP_SESSIONS%"=="N" (
    if exist "%INSTALL_DIR%\sessions" rmdir /S /Q "%INSTALL_DIR%\sessions" >nul 2>nul
    if exist "%INSTALL_DIR%\config.json" del /F /Q "%INSTALL_DIR%\config.json" >nul 2>nul
)

echo [OK] Atalhos, registro e executavel removidos.
if /I "%KEEP_SESSIONS%"=="N" (
    start "" /B cmd /c "timeout /t 1 >nul & rmdir /S /Q \"%INSTALL_DIR%\""
) else (
    echo      Sessoes gravadas preservadas em "%INSTALL_DIR%\sessions".
)
echo.
pause
exit /b 0
