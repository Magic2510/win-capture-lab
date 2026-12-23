# Stage 1 probe job: visible desktop? app window renders? screen recordable?
$ErrorActionPreference = "Continue"
git clone --depth 1 https://github.com/NExind/CursorSwarm.git app
pip install customtkinter pillow keyboard pywin32 pyautogui mss imageio-ffmpeg *>&1 | Out-File -Encoding utf8 out/pip.log
try { Set-DisplayResolution -Width 1920 -Height 1080 -Force *>&1 | Out-File -Encoding utf8 out/resolution.log } catch { "failed: $_" | Out-File -Encoding utf8 out/resolution.log }
try { Get-DisplayResolution *>&1 | Out-File -Append -Encoding utf8 out/resolution.log } catch { }
python scripts/probe.py *>&1 | Out-File -Encoding utf8 out/probe.log
exit 0
