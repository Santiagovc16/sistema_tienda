param(
    [ValidatePattern('^[0-9]+\.[0-9]+\.[0-9]+$')]
    [string]$Version = '1.0.0',
    [string]$Python = 'python'
)

$ErrorActionPreference = 'Stop'
$repositorio = Split-Path -Parent $PSScriptRoot

$compilador = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
if (-not $compilador) {
    $carpetas = @($env:ProgramFiles, ${env:ProgramFiles(x86)}, "$env:LOCALAPPDATA\Programs")
    $compilador = foreach ($carpeta in $carpetas) {
        if (-not $carpeta) { continue }
        foreach ($edicion in @('Inno Setup 7', 'Inno Setup 6')) {
            $candidato = Join-Path $carpeta "$edicion\ISCC.exe"
            if (Test-Path -LiteralPath $candidato -PathType Leaf) { $candidato }
        }
    }
    $compilador = $compilador | Select-Object -First 1
}
if (-not $compilador) {
    throw 'Instala Inno Setup 6 o 7 para compilar el instalador.'
}

Push-Location -LiteralPath $repositorio
try {
    $arquitectura = & $Python -c "import platform, struct; print(platform.machine().upper(), struct.calcsize('P'))"
    if ($LASTEXITCODE -ne 0 -or $arquitectura -ne 'AMD64 8') {
        throw 'Usa Python de 64 bits para Windows x64.'
    }

    $null = New-Item -ItemType Directory -Force -Path 'build'
    $metadata = (Get-Content -LiteralPath 'instalador\version-exe.txt' -Raw).Replace(
        'APP_VERSION_NUMEROS', ($Version -replace '\.', ', ')
    ).Replace('APP_VERSION_TEXTO', $Version)
    Set-Content -LiteralPath 'build\version-exe.txt' -Value $metadata -Encoding ascii

    & $Python -m PyInstaller --noconfirm --onedir --windowed --noupx --name SistemaTienda `
        --collect-data customtkinter --add-data 'recursos:recursos' --icon 'recursos\SistemaTienda.ico' `
        --version-file 'build\version-exe.txt' --workpath 'build\pyinstaller' --distpath 'build\paquete' app_visual.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller no pudo empaquetar Sistema Tienda.' }

    & $compilador /Qp "/DAppVersion=$Version" 'instalador\SistemaTienda.iss'
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup no pudo crear el instalador.' }

    $instalador = Get-Item -LiteralPath 'dist\SistemaTienda-Instalador-x64.exe'
    $checksum = (Get-FileHash -LiteralPath $instalador.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    Set-Content -LiteralPath ($instalador.FullName + '.sha256') -Encoding ascii -Value "$checksum  $($instalador.Name)"
    Write-Output $instalador.FullName
}
finally {
    Pop-Location
}
