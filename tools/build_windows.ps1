$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

python -m pip install -r requirements.txt
python -m pip install -r requirements-build.txt

$args = @(
    "--noconfirm",
    "--clean",
    "--windowed",
    "--name", "ToWav",
    "--add-data", "towav/assets;towav/assets"
)

$icon = Join-Path $root "ToWav.ico"
if (Test-Path $icon) {
    $args += @("--icon", $icon)
}

$ffmpegBin = Join-Path $root "vendor/ffmpeg/bin"
if (Test-Path (Join-Path $ffmpegBin "ffmpeg.exe")) {
    $args += @("--add-binary", "$(Join-Path $ffmpegBin 'ffmpeg.exe');ffmpeg/bin")
}
if (Test-Path (Join-Path $ffmpegBin "ffprobe.exe")) {
    $args += @("--add-binary", "$(Join-Path $ffmpegBin 'ffprobe.exe');ffmpeg/bin")
}
if (Test-Path (Join-Path $ffmpegBin "ffplay.exe")) {
    $args += @("--add-binary", "$(Join-Path $ffmpegBin 'ffplay.exe');ffmpeg/bin")
}

$args += "main.py"

python -m PyInstaller @args

Write-Host ""
Write-Host "Built: $root\dist\ToWav\ToWav.exe"
Write-Host "Zip the dist\ToWav folder for a portable Windows build."
