# Scripted screen recording of a desktop app on a temporary Windows machine.
$ErrorActionPreference = "Continue"
New-Item -ItemType Directory -Force out | Out-Null
Get-ChildItem out -Force | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force out/shots | Out-Null
New-Item -ItemType Directory -Force C:\LX | Out-Null
try {
  Invoke-WebRequest -Uri "https://github.com/lyswhut/lx-music-desktop/releases/download/v2.12.7/lx-music-desktop-v2.12.7-win_x64-green.7z" -OutFile "C:\LX\lx.7z" -UseBasicParsing
  (Get-Item "C:\LX\lx.7z" | Select-Object Name, Length | Out-String) | Out-File -Encoding utf8 out/download.log
  7z x "C:\LX\lx.7z" -oC:\LX -y *>&1 | Select-Object -Last 6 | Out-File -Append -Encoding utf8 out/download.log
  $exe = Get-ChildItem C:\LX -Recurse -Filter "lx-music-desktop.exe" | Select-Object -First 1
  if ($exe -and $exe.DirectoryName -ne "C:\LX") { Copy-Item -Path (Join-Path $exe.DirectoryName "*") -Destination "C:\LX" -Recurse -Force }
  (Get-ChildItem C:\LX | Select-Object Name, Length | Out-String) | Out-File -Append -Encoding utf8 out/download.log
} catch { "download failed: $_" | Out-File -Append -Encoding utf8 out/download.log }
pip install pillow mss imageio-ffmpeg websocket-client *>&1 | Out-File -Encoding utf8 out/pip.log
try { Set-DisplayResolution -Width 1920 -Height 1080 -Force *>&1 | Out-File -Encoding utf8 out/resolution.log } catch { "failed: $_" | Out-File -Encoding utf8 out/resolution.log }
try { Get-DisplayResolution *>&1 | Out-File -Append -Encoding utf8 out/resolution.log } catch { }
$env:PYTHONUNBUFFERED = "1"
$env:PYTHONIOENCODING = "utf-8"
python scripts/drive.py *>&1 | Out-File -Encoding utf8 out/drive.log
exit 0
