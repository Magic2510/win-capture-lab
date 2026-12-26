# Scripted screen recording of a desktop app on a temporary Windows machine.
$ErrorActionPreference = "Continue"
New-Item -ItemType Directory -Force out | Out-Null
Get-ChildItem out -Force | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force out/shots | Out-Null
New-Item -ItemType Directory -Force C:\Music | Out-Null
try {
  Invoke-WebRequest -Uri "https://github.com/cheng8214/LenoMusic/releases/latest/download/LenoMusic.exe" -OutFile "C:\Music\LenoMusic.exe" -UseBasicParsing
  (Get-Item "C:\Music\LenoMusic.exe" | Select-Object Name, Length | Out-String) | Out-File -Encoding utf8 out/download.log
} catch { "download failed: $_" | Out-File -Encoding utf8 out/download.log }
pip install pillow mss imageio-ffmpeg *>&1 | Out-File -Encoding utf8 out/pip.log
try { Set-DisplayResolution -Width 1920 -Height 1080 -Force *>&1 | Out-File -Encoding utf8 out/resolution.log } catch { "failed: $_" | Out-File -Encoding utf8 out/resolution.log }
try { Get-DisplayResolution *>&1 | Out-File -Append -Encoding utf8 out/resolution.log } catch { }
$env:PYTHONUNBUFFERED = "1"
$env:PYTHONIOENCODING = "utf-8"
python scripts/drive.py *>&1 | Out-File -Encoding utf8 out/drive.log
exit 0
