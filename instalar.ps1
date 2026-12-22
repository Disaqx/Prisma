# Instala Prisma en esta misma carpeta. Se puede repetir sin problema.
param([switch]$SinAcceso)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'
$raiz = $PSScriptRoot
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("prisma-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory $tmp | Out-Null

# Cada descarga es una version fija y se comprueba: si el archivo no es exactamente este, se para.
function Get-Checked($url, $sha, $nombre) {
    $f = Join-Path $tmp $nombre
    Write-Host "Bajando $nombre ..."
    Invoke-WebRequest $url -OutFile $f -UseBasicParsing
    $real = (Get-FileHash $f -Algorithm SHA256).Hash
    if ($real -ne $sha) { throw "$nombre no coincide con el original. Esperado $sha, recibido $real" }
    $f
}
try {
    if (-not (Test-Path "$raiz\.uv\uv.exe")) {
        $z = Get-Checked 'https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip' '4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f' 'uv.zip'
        Expand-Archive $z "$raiz\.uv" -Force
    }
    $uv = "$raiz\.uv\uv.exe"
    if (-not (Test-Path "$raiz\.venv\Scripts\pythonw.exe")) {
        Write-Host 'Preparando Python 3.12 ...'
        & $uv venv --quiet --python 3.12 "$raiz\.venv"
        if ($LASTEXITCODE) { throw 'No se pudo preparar Python' }
    }
    & $uv pip install --quiet --python "$raiz\.venv\Scripts\python.exe" -r "$raiz\requirements.txt"
    if ($LASTEXITCODE) { throw 'No se pudieron instalar las librerias de Python' }

    if (-not (Test-Path "$raiz\lhm\LibreHardwareMonitorLib.dll")) {
        $z = Get-Checked 'https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/download/v0.9.6/LibreHardwareMonitor.zip' '086d9f1b5a99e643edc2cfaaac16051685b551e4c5ac0b32a57c58c0e529c001' 'LibreHardwareMonitor.zip'
        Expand-Archive $z "$raiz\lhm" -Force
    }
    if (-not (Test-Path "$raiz\motor\PrismaLuces.exe")) {
        $z = Get-Checked 'https://codeberg.org/OpenRGB/OpenRGB/releases/download/release_1.1/OpenRGB_1.1_Windows_64_8e16de2.zip' '63291726c6fc84eb479ef2ee752e97e1187f6ce9c49fd27eee40ded588a8172a' 'OpenRGB.zip'
        Expand-Archive $z "$tmp\orgb" -Force
        New-Item -ItemType Directory "$raiz\motor" -Force | Out-Null
        Copy-Item "$tmp\orgb\OpenRGB Windows 64-bit\*" "$raiz\motor" -Recurse -Force
        # Con otro nombre: L-Connect vigila "OpenRGB.exe" y, si ve uno ajeno, abre el suyo encima
        Move-Item "$raiz\motor\OpenRGB.exe" "$raiz\motor\PrismaLuces.exe" -Force
    }
    if (-not (Test-Path 'HKLM:\SYSTEM\CurrentControlSet\Services\PawnIO')) {
        $f = Get-Checked 'https://github.com/namazso/PawnIO.Setup/releases/download/2.2.0/PawnIO_setup.exe' '1f519a22e47187f70a1379a48ca604981c4fcf694f4e65b734aaa74a9fba3032' 'PawnIO_setup.exe'
        Write-Host 'Se abre el instalador de PawnIO, el controlador firmado que lee los sensores. Sigue sus pasos.'
        Start-Process $f -Wait
    }
    if (-not $SinAcceso) {
        # En el escritorio y en el menu Inicio, para que lo encuentre el buscador de Windows
        foreach ($sitio in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
            $l = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $sitio 'Prisma.lnk'))
            $l.TargetPath = "$raiz\.venv\Scripts\pythonw.exe"
            $l.Arguments = "`"$raiz\prisma.py`""
            $l.WorkingDirectory = $raiz
            $l.IconLocation = "$raiz\prisma.ico"
            $l.Description = 'Luces, temperaturas y ventiladores'
            $l.Save()
        }
    }
    Write-Host ''
    Write-Host 'Listo. Abre Prisma desde el escritorio.' -ForegroundColor Green
} finally {
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
