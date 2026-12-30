# Scripted screen recording of a desktop app on a temporary Windows machine.
$ErrorActionPreference = "Continue"
New-Item -ItemType Directory -Force out | Out-Null
Get-ChildItem out -Force | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force out/shots | Out-Null
New-Item -ItemType Directory -Force C:\Paw | Out-Null
try {
  Invoke-WebRequest -Uri "https://github.com/miniongk/PawCursor/releases/download/v2.5.0/PawCursor-win-x64.zip" -OutFile "C:\Paw\paw.zip" -UseBasicParsing
  (Get-Item "C:\Paw\paw.zip" | Select-Object Name, Length | Out-String) | Out-File -Encoding utf8 out/download.log
  (Get-FileHash "C:\Paw\paw.zip" -Algorithm SHA256 | Out-String) | Out-File -Append -Encoding utf8 out/download.log
  Expand-Archive -Path "C:\Paw\paw.zip" -DestinationPath "C:\Paw\app" -Force
  (Get-ChildItem C:\Paw\app -Recurse -Depth 2 | Select-Object FullName, Length | Out-String -Width 300) | Out-File -Append -Encoding utf8 out/download.log
} catch { "download failed: $_" | Out-File -Append -Encoding utf8 out/download.log }
try { Set-Culture zh-CN; Set-WinUILanguageOverride -Language zh-CN; Set-WinUserLanguageList zh-CN -Force; (Get-Culture | Out-String) | Out-File -Encoding utf8 out/lang.log; (Get-UICulture | Out-String) | Out-File -Append -Encoding utf8 out/lang.log } catch { "lang failed: $_" | Out-File -Append -Encoding utf8 out/lang.log }
pip install pillow mss imageio-ffmpeg *>&1 | Out-File -Encoding utf8 out/pip.log
try { Set-DisplayResolution -Width 1920 -Height 1080 -Force *>&1 | Out-File -Encoding utf8 out/resolution.log } catch { "failed: $_" | Out-File -Encoding utf8 out/resolution.log }
try { Get-DisplayResolution *>&1 | Out-File -Append -Encoding utf8 out/resolution.log } catch { }
$env:PYTHONUNBUFFERED = "1"
$env:PYTHONIOENCODING = "utf-8"
python scripts/drive.py *>&1 | Out-File -Encoding utf8 out/drive.log
# release every handle on out/ so the results can be packed
Get-Process PawCursor, ffmpeg*, python*, pythonw* -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 3
exit 0
