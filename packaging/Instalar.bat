@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "APP_NAME=EPHS GTA V Replayer"
set "APP_ID=EPHS-GTA5-Replayer"
set "EXE_NAME=EPHS-GTA5-Replayer.exe"
set "INSTALL_DIR=%LOCALAPPDATA%\Programs\%APP_ID%"
set "START_MENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs\%APP_NAME%.lnk"
set "DESKTOP_LNK=%USERPROFILE%\Desktop\%APP_NAME%.lnk"

if not exist "%EXE_NAME%" (
    echo [ERRO] %EXE_NAME% nao encontrado ao lado deste instalador.
    pause
    exit /b 1
)

echo [EPHS] Instalando %APP_NAME% em "%INSTALL_DIR%"...
if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"

copy /Y "%EXE_NAME%" "%INSTALL_DIR%\%EXE_NAME%" >nul
if errorlevel 1 (
    echo [ERRO] Falha ao copiar %EXE_NAME%. Feche o programa se estiver aberto.
    pause
    exit /b 1
)

if exist "config.json" (
    if not exist "%INSTALL_DIR%\config.json" (
        copy /Y "config.json" "%INSTALL_DIR%\config.json" >nul
    )
)

if exist "Desinstalar.bat" (
    copy /Y "Desinstalar.bat" "%INSTALL_DIR%\Desinstalar.bat" >nul
)

echo [EPHS] Criando atalhos no Menu Iniciar e Area de Trabalho...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$ws = New-Object -ComObject WScript.Shell; " ^
    "$s1 = $ws.CreateShortcut('%START_MENU%'); $s1.TargetPath = '%INSTALL_DIR%\%EXE_NAME%'; $s1.WorkingDirectory = '%INSTALL_DIR%'; $s1.IconLocation = '%INSTALL_DIR%\%EXE_NAME%,0'; $s1.Save(); " ^
    "$s2 = $ws.CreateShortcut('%DESKTOP_LNK%'); $s2.TargetPath = '%INSTALL_DIR%\%EXE_NAME%'; $s2.WorkingDirectory = '%INSTALL_DIR%'; $s2.IconLocation = '%INSTALL_DIR%\%EXE_NAME%,0'; $s2.Save();"
if errorlevel 1 (
    echo [AVISO] Nao foi possivel criar um ou mais atalhos.
)

echo [EPHS] Registrando desinstalador em HKCU (Configuracoes - Aplicativos)...
set "UNINST_KEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\%APP_ID%"
reg add "%UNINST_KEY%" /v "DisplayName" /t REG_SZ /d "%APP_NAME%" /f >nul
reg add "%UNINST_KEY%" /v "DisplayVersion" /t REG_SZ /d "0.1.0" /f >nul
reg add "%UNINST_KEY%" /v "Publisher" /t REG_SZ /d "EPHS" /f >nul
reg add "%UNINST_KEY%" /v "InstallLocation" /t REG_SZ /d "%INSTALL_DIR%" /f >nul
reg add "%UNINST_KEY%" /v "DisplayIcon" /t REG_SZ /d "%INSTALL_DIR%\%EXE_NAME%,0" /f >nul
reg add "%UNINST_KEY%" /v "UninstallString" /t REG_SZ /d "\"%INSTALL_DIR%\Desinstalar.bat\"" /f >nul
reg add "%UNINST_KEY%" /v "NoModify" /t REG_DWORD /d 1 /f >nul
reg add "%UNINST_KEY%" /v "NoRepair" /t REG_DWORD /d 1 /f >nul

echo.
echo [OK] %APP_NAME% instalado com sucesso!
echo      Local: %INSTALL_DIR%
echo      Atalho criado na Area de Trabalho e no Menu Iniciar.
echo.
pause
exit /b 0
