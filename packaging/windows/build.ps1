param(
    [switch]$SourceOnly
)

$ErrorActionPreference = "Stop"
$WindowsDir = $PSScriptRoot
$Root = [IO.Path]::GetFullPath((Join-Path $WindowsDir "..\.."))
$WorkDir = Join-Path $WindowsDir "work"
$OutputDir = Join-Path $Root "dist\windows"
$Manifest = Get-Content -Raw -Encoding UTF8 (Join-Path $WindowsDir "package-manifest.json") |
    ConvertFrom-Json

Push-Location $Root
try {
    if ($SourceOnly) {
        python packaging/windows/validate_package.py --allow-missing-local-assets
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        Write-Host "Source-only Windows packaging validation passed."
        exit 0
    }

    python packaging/windows/validate_package.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    New-Item -ItemType Directory -Force -Path $WorkDir, $OutputDir | Out-Null

    $UvZip = Join-Path $WorkDir "uv-x86_64-pc-windows-msvc.zip"
    Invoke-WebRequest -UseBasicParsing -Uri $Manifest.uv.url -OutFile $UvZip
    $UvHash = (Get-FileHash -Algorithm SHA256 $UvZip).Hash.ToLowerInvariant()
    if ($UvHash -ne $Manifest.uv.sha256) {
        throw "uv checksum mismatch: expected $($Manifest.uv.sha256), received $UvHash"
    }
    $UvExtract = Join-Path $WorkDir "uv"
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $UvExtract
    Expand-Archive -Force $UvZip $UvExtract
    Copy-Item -Force (Join-Path $UvExtract "uv.exe") (Join-Path $WorkDir "uv.exe")

    $Csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    if (-not (Test-Path $Csc)) { throw "C# compiler not found: $Csc" }
    & $Csc /nologo /target:winexe /optimize+ `
        /reference:System.dll /reference:System.Windows.Forms.dll `
        /out:"$WorkDir\TrungVietViDep.exe" "$WindowsDir\Launcher.cs"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    $IsccCandidates = @(
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
    )
    $Iscc = $IsccCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if (-not $Iscc) { throw "ISCC.exe not found. Install Inno Setup 6." }
    & $Iscc (Join-Path $WindowsDir "installer.iss")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    $BuiltInstaller = Join-Path $WindowsDir "dist\TrungVietViDep-Setup.exe"
    if (-not (Test-Path $BuiltInstaller)) { throw "Inno Setup did not create $BuiltInstaller" }
    $Installer = Join-Path $OutputDir "TrungVietViDep-Setup.exe"
    $ChecksumPath = Join-Path $OutputDir "TrungVietViDep-Setup.exe.sha256"
    Copy-Item -Force $BuiltInstaller $Installer
    $Hash = (Get-FileHash -Algorithm SHA256 $Installer).Hash.ToLowerInvariant()
    "$Hash *TrungVietViDep-Setup.exe" |
        Set-Content -Encoding ASCII $ChecksumPath
    Write-Host "Built: $Installer"
    Write-Host "SHA-256: $Hash"
}
finally {
    Pop-Location
}
