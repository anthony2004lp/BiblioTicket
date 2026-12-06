# Construye el ejecutable local de BiblioTicket en dist\BiblioTicket.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    throw "Falta .venv. Cree el entorno e instale .[dev] antes de empaquetar."
}

# PyInstaller escribe progreso en stderr; en Windows PowerShell eso no es un fallo.
$previous = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $python -m PyInstaller --noconfirm --clean (Join-Path $PSScriptRoot "biblioticket.spec")
$code = $LASTEXITCODE
$ErrorActionPreference = $previous
if ($code -ne 0) {
    throw "PyInstaller falló con código $code."
}

Write-Host "Ejecutable creado en $root\dist\BiblioTicket\BiblioTicket.exe"
