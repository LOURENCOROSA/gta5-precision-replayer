$ErrorActionPreference = "Stop"
$proj = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $proj

$venvPy = Join-Path $proj ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Write-Host "[EPHS] Criando .venv com Python 3.14 via uv..."
    uv venv .venv --python 3.14
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    uv pip install --python $venvPy -r requirements.txt
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$pyinstallerExe = Join-Path $proj ".venv\Scripts\pyinstaller.exe"
if (-not (Test-Path $pyinstallerExe)) {
    Write-Host "[EPHS] Instalando PyInstaller 6.22.3..."
    uv pip install --python $venvPy "pyinstaller==6.22.3"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$icoPath = Join-Path $proj "assets\ephs_icon.ico"
if (-not (Test-Path $icoPath)) {
    Write-Host "[EPHS] Gerando icone assets\ephs_icon.ico..."
    $genPy = Join-Path $proj "packaging\make_icon.py"
    & $venvPy $genPy $icoPath
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host "[EPHS] Limpando build/ e dist/..."
if (Test-Path (Join-Path $proj "build")) { Remove-Item -Recurse -Force (Join-Path $proj "build") }
if (Test-Path (Join-Path $proj "dist")) { Remove-Item -Recurse -Force (Join-Path $proj "dist") }

Write-Host "[EPHS] Compilando EPHS-GTA5-Replayer.exe com PyInstaller..."
& $pyinstallerExe --noconfirm --clean "ephs_replayer.spec"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Copy-Item -Force (Join-Path $proj "config.json") (Join-Path $proj "dist\config.json")
Copy-Item -Force (Join-Path $proj "packaging\Instalar.bat") (Join-Path $proj "dist\Instalar.bat")
Copy-Item -Force (Join-Path $proj "packaging\Desinstalar.bat") (Join-Path $proj "dist\Desinstalar.bat")

$exeOut = Join-Path $proj "dist\EPHS-GTA5-Replayer.exe"
if (-not (Test-Path $exeOut)) {
    throw "Executavel nao foi gerado em $exeOut"
}
$sizeMb = [Math]::Round((Get-Item $exeOut).Length / 1MB, 2)
Write-Host "[OK] Build concluido: $exeOut ($sizeMb MB)"
exit 0
