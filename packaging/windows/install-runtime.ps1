param(
    [Parameter(Mandatory = $true)]
    [string]$InstallDir,
    [string]$PayloadDir = $InstallDir
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$InstallDir = [IO.Path]::GetFullPath($InstallDir)
$PayloadDir = [IO.Path]::GetFullPath($PayloadDir)
$LogDir = Join-Path $InstallDir "logs"
$SetupDir = Join-Path $InstallDir "setup"
$DownloadDir = Join-Path $SetupDir "downloads"
New-Item -ItemType Directory -Force -Path $LogDir, $DownloadDir | Out-Null
$LogPath = Join-Path $LogDir "setup.log"
Start-Transcript -Path $LogPath -Append

try {
    $ManifestPath = Join-Path $PayloadDir "packaging\windows\package-manifest.json"
    $Manifest = Get-Content -Raw -Encoding UTF8 $ManifestPath | ConvertFrom-Json
    $UvExe = Join-Path $SetupDir "uv.exe"
    if (-not (Test-Path $UvExe)) {
        throw "Không tìm thấy uv.exe trong bộ cài: $UvExe"
    }

    $env:UV_PYTHON_INSTALL_DIR = Join-Path $InstallDir "python"
    $env:UV_CACHE_DIR = Join-Path $InstallDir "cache\uv"
    $env:UV_NO_MODIFY_PATH = "1"
    & $UvExe python install $Manifest.python
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    $RuntimeDir = Join-Path $InstallDir "runtime"
    & $UvExe venv --clear --python $Manifest.python $RuntimeDir
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $PythonExe = Join-Path $RuntimeDir "Scripts\python.exe"

    & $UvExe pip install --python $PythonExe torch torchvision torchaudio `
        --index-url "https://download.pytorch.org/whl/cu128"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $UvExe pip install --python $PythonExe `
        --requirements (Join-Path $PayloadDir "packaging\windows\requirements-windows.txt")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $UvExe pip install --python $PythonExe --editable (Join-Path $PayloadDir "Kokoro-Vietnamese-main")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $UvExe pip install --python $PythonExe `
        --requirements (Join-Path $PayloadDir "tools\Retrieval-based-Voice-Conversion-WebUI\requirements-py311.txt")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    $FfmpegZip = Join-Path $DownloadDir "ffmpeg.zip"
    $needsDownload = $true
    if (Test-Path $FfmpegZip) {
        $existingHash = (Get-FileHash -Algorithm SHA256 $FfmpegZip).Hash.ToLowerInvariant()
        $needsDownload = $existingHash -ne $Manifest.ffmpeg.sha256
    }
    if ($needsDownload) {
        Invoke-WebRequest -UseBasicParsing -Uri $Manifest.ffmpeg.url -OutFile $FfmpegZip
    }
    $actualHash = (Get-FileHash -Algorithm SHA256 $FfmpegZip).Hash.ToLowerInvariant()
    if ($actualHash -ne $Manifest.ffmpeg.sha256) {
        throw "FFmpeg checksum không hợp lệ. Mong đợi $($Manifest.ffmpeg.sha256), nhận $actualHash"
    }
    $FfmpegExtract = Join-Path $DownloadDir "ffmpeg"
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $FfmpegExtract
    Expand-Archive -Force $FfmpegZip $FfmpegExtract
    $FfmpegBin = Get-ChildItem -Recurse -Directory $FfmpegExtract |
        Where-Object { $_.Name -eq "bin" } | Select-Object -First 1
    if (-not $FfmpegBin) { throw "Không tìm thấy thư mục bin trong gói FFmpeg." }
    $BinDir = Join-Path $InstallDir "bin"
    New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
    Copy-Item -Force (Join-Path $FfmpegBin.FullName "ffmpeg.exe") $BinDir
    Copy-Item -Force (Join-Path $FfmpegBin.FullName "ffprobe.exe") $BinDir

    $env:PYTHONPATH = Join-Path $InstallDir "backend\src"
    $env:AI_DUBBING_PROJECT_ROOT = $InstallDir
    & $PythonExe (Join-Path $PayloadDir "packaging\windows\self_check.py") `
        --install-dir $InstallDir --json
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "Cài đặt runtime hoàn tất."
}
catch {
    Write-Error $_
    exit 1
}
finally {
    Stop-Transcript
}
