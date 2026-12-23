"""Stage 1 probe: is there a visible desktop, does the app window render, can the screen be recorded?"""
import glob, os, subprocess, sys, time, traceback
import mss, mss.tools

OUT = "out"

def shot(name, region=None):
    with mss.mss() as s:
        m = region or s.monitors[0]
        img = s.grab(m)
        mss.tools.to_png(img.rgb, img.size, output=os.path.join(OUT, name))
        print(name, img.size, flush=True)

def windows():
    import win32gui
    acc = []
    def cb(h, _):
        if win32gui.IsWindowVisible(h) and win32gui.GetWindowText(h):
            acc.append((h, win32gui.GetWindowText(h), win32gui.GetWindowRect(h)))
    win32gui.EnumWindows(cb, None)
    return acc

shot("01_desktop.png")
src = sorted(glob.glob("app/src/cursor_swarm_v*.py"))
print("sources:", src, flush=True)
app = subprocess.Popen([sys.executable, os.path.abspath(src[-1])],
                       stdout=open(os.path.join(OUT, "app_stdout.log"), "w"), stderr=subprocess.STDOUT)
panel = None
for i in range(4):
    time.sleep(7)
    print("app running:", app.poll() is None, flush=True)
    shot(f"02_app_{i}.png")
    try:
        ws = windows()
        for h, t, r in ws:
            print("window:", repr(t), r, flush=True)
            if "swarm" in t.lower() and (r[2] - r[0]) > 400:
                panel = (h, t, r)
    except Exception:
        traceback.print_exc()
    if panel:
        break

if panel:
    l, t, r, b = panel[2]
    try:
        shot("03_panel.png", {"left": max(l, 0), "top": max(t, 0), "width": r - l, "height": b - t})
    except Exception:
        traceback.print_exc()
else:
    print("panel window not found", flush=True)

# short recording test while the mouse moves (does the full-screen effect layer get captured?)
try:
    import imageio_ffmpeg, pyautogui
    pyautogui.FAILSAFE = False
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    rec = subprocess.Popen([ff, "-y", "-f", "gdigrab", "-framerate", "30", "-draw_mouse", "1", "-i", "desktop",
                            "-t", "8", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                            os.path.join(OUT, "04_rec_test.mp4")],
                           stdout=open(os.path.join(OUT, "ffmpeg.log"), "w"), stderr=subprocess.STDOUT)
    time.sleep(1.5)
    w, h = pyautogui.size()
    print("screen:", w, h, flush=True)
    pts = [(w * 0.2, h * 0.3), (w * 0.8, h * 0.3), (w * 0.8, h * 0.8), (w * 0.2, h * 0.8), (w * 0.5, h * 0.5)]
    for x, y in pts:
        pyautogui.moveTo(int(x), int(y), duration=1.0)
    shot("05_after_move.png")
    rec.wait(timeout=30)
    print("rec exit:", rec.returncode, flush=True)
except Exception:
    traceback.print_exc()

print("app still running:", app.poll() is None, flush=True)
app.terminate()
