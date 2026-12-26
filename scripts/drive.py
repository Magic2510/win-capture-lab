"""Driver: clean backdrop, start the app, operate it with real mouse/keyboard input and record the screen
scene by scene. The app draws its own window, so control positions are taken relative to the window rectangle."""
import ctypes
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import traceback
from ctypes import wintypes

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

import mss
from PIL import Image
import imageio_ffmpeg

OUT = os.path.abspath("out")
SHOTS = os.path.join(OUT, "shots")
os.makedirs(SHOTS, exist_ok=True)
FF = imageio_ffmpeg.get_ffmpeg_exe()
u = ctypes.windll.user32
u.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
u.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_void_p]
SW, SH = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
T0 = time.time()
BUDGET = float(os.environ.get("DRIVE_BUDGET", "560"))
random.seed(7)
REC = {"t0": None, "name": None}
SHOT_N = [0]
RESULTS = []
APP_EXE = r"C:\Music\LenoMusic.exe"
QUERY = "\u5468\u6770\u4f26"
WIN = {"h": None, "x": 0, "y": 0, "w": 1187, "h_": 766}
BASE_W, BASE_H = 680, 766


def log(*a):
    t = time.time()
    scene = f" {REC['name']}+{t - REC['t0']:.1f}" if REC["t0"] else ""
    print(f"[{t - T0:6.1f}{scene}]", *a, flush=True)


def left():
    return BUDGET - (time.time() - T0)


EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)


def windows():
    acc = []

    def cb(h, _):
        if u.IsWindowVisible(h):
            n = u.GetWindowTextLengthW(h)
            buf = ctypes.create_unicode_buffer(n + 2)
            u.GetWindowTextW(h, buf, n + 1)
            cbuf = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(h, cbuf, 63)
            r = wintypes.RECT()
            u.GetWindowRect(h, ctypes.byref(r))
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            acc.append({"h": h, "title": buf.value, "cls": cbuf.value, "rect": (r.left, r.top, r.right, r.bottom),
                        "pid": pid.value})
        return True

    u.EnumWindows(EnumProc(cb), 0)
    return acc


def app_windows():
    return [w for w in windows() if "Leno" in w["title"] and (w["rect"][2] - w["rect"][0]) > 300]


def grab(box=None):
    with mss.mss() as s:
        mon = s.monitors[0]
        if box:
            mon = {"left": int(box[0]), "top": int(box[1]), "width": int(box[2] - box[0]), "height": int(box[3] - box[1])}
        img = s.grab(mon)
        return Image.frombytes("RGB", img.size, img.bgra, "raw", "BGRX")


def shot(name):
    SHOT_N[0] += 1
    fn = os.path.join(SHOTS, f"{SHOT_N[0]:02d}_{name}.jpg")
    try:
        grab().save(fn, quality=85)
        log("shot", os.path.basename(fn))
    except Exception as exc:
        log("shot failed", name, repr(exc))


def pos():
    p = wintypes.POINT()
    u.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def move(x, y, dur=None, curve=True):
    x0, y0 = pos()
    dist = math.hypot(x - x0, y - y0)
    if dist < 2:
        return
    if dur is None:
        dur = min(1.1, max(0.32, 0.22 + dist / 1500.0))
    off = (random.uniform(-0.07, 0.07) * dist) if curve else 0.0
    nx, ny = -(y - y0) / dist, (x - x0) / dist
    cx, cy = (x0 + x) / 2 + nx * off, (y0 + y) / 2 + ny * off
    t_start = time.perf_counter()
    while True:
        t = (time.perf_counter() - t_start) / dur
        if t >= 1:
            break
        s = t * t * (3 - 2 * t)
        px = (1 - s) ** 2 * x0 + 2 * (1 - s) * s * cx + s * s * x
        py = (1 - s) ** 2 * y0 + 2 * (1 - s) * s * cy + s * s * y
        u.SetCursorPos(int(round(px)), int(round(py)))
        time.sleep(0.006)
    u.SetCursorPos(int(x), int(y))


def click(hold=0.09):
    u.mouse_event(0x0002, 0, 0, 0, None)
    time.sleep(hold)
    u.mouse_event(0x0004, 0, 0, 0, None)


def dclick():
    click(0.05)
    time.sleep(0.09)
    click(0.05)


def rclick(hold=0.09):
    u.mouse_event(0x0008, 0, 0, 0, None)
    time.sleep(hold)
    u.mouse_event(0x0010, 0, 0, 0, None)


def wheel(notches, gap=0.22):
    d = 120 if notches > 0 else -120
    for _ in range(abs(int(notches))):
        u.mouse_event(0x0800, 0, 0, d & 0xFFFFFFFF, None)
        time.sleep(gap)


def key(vk, hold=0.06):
    u.keybd_event(vk, 0, 0, None)
    time.sleep(hold)
    u.keybd_event(vk, 0, 2, None)


VK_RETURN, VK_ESC = 0x0D, 0x1B


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def type_text(text, gap=0.38):
    for ch in text:
        for flags in (0x0004, 0x0004 | 0x0002):
            inp = INPUT(type=1, u=_U(ki=KEYBDINPUT(0, ord(ch), flags, 0, None)))
            u.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
            time.sleep(0.03)
        time.sleep(gap)


def pause(s=1.5):
    time.sleep(s)


# ---------- window-relative points (layout measured on the app's own 1187x766 window) ----------
def P(x, y, ax="l", ay="t"):
    """ax: l = anchored to left edge, r = right edge; ay: t = top, b = bottom."""
    px = WIN["x"] + (x if ax == "l" else WIN["w"] - (BASE_W - x))
    py = WIN["y"] + (y if ay == "t" else WIN["h_"] - (BASE_H - y))
    return int(px), int(py)


def row(i, x=150):
    return P(x, 236 + 26 * i)


def go(pt, before=0.4):
    move(pt[0], pt[1])
    time.sleep(before)


def refresh_win():
    ws = app_windows()
    if not ws:
        return None
    ws.sort(key=lambda w: -(w["rect"][2] - w["rect"][0]) * (w["rect"][3] - w["rect"][1]))
    w = ws[0]
    c = wintypes.RECT()
    u.GetClientRect(w["h"], ctypes.byref(c))
    o = wintypes.POINT(0, 0)
    u.ClientToScreen(w["h"], ctypes.byref(o))
    WIN.update(h=w["h"], x=o.x, y=o.y, w=c.right, h_=c.bottom)
    return w


def dark_count(box, thr=110):
    im = grab(box).convert("L")
    return sum(1 for p in im.getdata() if p < thr)


def blue_count(box):
    im = grab(box)
    return sum(1 for (r, g, b) in im.getdata() if b > 150 and b - r > 60)


def region_sig(box):
    im = grab(box).convert("L").resize((48, 32))
    return list(im.getdata())


def sig_diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


# ---------- recording ----------
def rec_cmd(path):
    return [FF, "-y", "-f", "gdigrab", "-framerate", "30", "-draw_mouse", "1", "-i", "desktop",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p", path]


def probe(path):
    try:
        p = subprocess.run([FF, "-i", path, "-map", "0:v:0", "-c", "copy", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=60)
        fr = re.findall(r"frame=\s*(\d+)", p.stderr)
        du = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", p.stderr)
        frames = int(fr[-1]) if fr else 0
        dur = (int(du.group(1)) * 3600 + int(du.group(2)) * 60 + float(du.group(3))) if du else 0.0
        return frames, dur, (frames / dur if dur > 0 else 0.0)
    except Exception as exc:
        log("probe failed", repr(exc))
        return 0, 0.0, 0.0


class Recorder:
    def __init__(self):
        self.p = None
        self.path = None
        self.logf = None

    def start(self, name):
        self.path = os.path.join(OUT, name + ".mp4")
        self.logf = open(os.path.join(OUT, name + ".ffmpeg.log"), "w")
        self.p = subprocess.Popen(rec_cmd(self.path), stdin=subprocess.PIPE, stdout=self.logf, stderr=subprocess.STDOUT)
        time.sleep(1.3)
        REC["t0"], REC["name"] = time.time() - 0.5, name
        log("recording started")

    def stop(self):
        if not self.p:
            return
        name = REC["name"]
        try:
            self.p.stdin.write(b"q")
            self.p.stdin.flush()
        except Exception:
            pass
        try:
            self.p.wait(timeout=20)
        except Exception:
            self.p.terminate()
        self.logf.close()
        REC["t0"], REC["name"] = None, None
        fr, du, fps = probe(self.path)
        size = os.path.getsize(self.path) if os.path.exists(self.path) else 0
        log(f"recording stopped {name}: frames={fr} dur={du:.2f}s fps={fps:.2f} size={size}")
        RESULTS.append({"file": name + ".mp4", "frames": fr, "dur": du, "fps": round(fps, 2), "size": size})
        self.p = None


R = Recorder()


def scene(name, fn, need=40):
    if left() < need:
        log("SKIP scene (time budget)", name)
        RESULTS.append({"file": name, "skipped": True})
        return
    try:
        R.start(name)
        pause(1.5)
        fn()
        pause(1.5)
    except Exception:
        log("scene error", name)
        traceback.print_exc()
    finally:
        R.stop()


# ---------- scenes ----------
SRC = [("kuwo", 72), ("netease", 138), ("kugou", 217), ("qq", 284), ("yinyueku", 437)]


def s01_overview():
    """Hook / transition lines: the app window as it opens, slow look around."""
    go(P(230, 60))
    pause(1.5)
    go(P(250, 97))
    pause(1.5)
    go(P(600, 420))
    pause(2.0)
    go(P(700, 645, ay="b"))
    pause(1.5)
    shot("s01_overview")


def s02_sources():
    """'five sources': go over the five source checkboxes; tick the ones that are not ticked yet."""
    for name, x in SRC:
        pt = P(x, 97)
        go(pt, 0.5)
        box = (pt[0] - 11, pt[1] - 11, pt[0] + 11, pt[1] + 11)
        u.SetCursorPos(pt[0] + 28, pt[1] + 20)
        time.sleep(0.25)
        n = blue_count(box)
        u.SetCursorPos(pt[0], pt[1])
        time.sleep(0.2)
        log("source", name, "blue pixels", n)
        if n < 12:
            click()
            log("ticked", name)
        pause(1.1)
    go(P(520, 97))
    pause(1.5)
    shot("s02_sources")


def s03_search():
    """'search by song / artist / album': type a query for real, press search, results fill the list."""
    list_box = P(20, 225) + P(1040, 560)
    in_box = P(50, 48) + P(415, 72)
    before_list = region_sig(list_box)
    go(P(230, 60))
    click()
    pause(0.8)
    d0 = dark_count(in_box)
    type_text(QUERY)
    pause(0.8)
    d1 = dark_count(in_box)
    log("input dark pixels before/after typing", d0, d1)
    shot("s03_typed")
    pause(0.8)
    go(P(473, 60), 0.6)
    click()
    log("search clicked")
    t = time.time()
    changed = False
    entered = False
    while time.time() - t < 40:
        time.sleep(1.0)
        if not entered and time.time() - t > 8 and int(time.time() - t) in (8, 9):
            entered = True
            shot("s03_wait8")
            go(P(230, 60), 0.3)
            click()
            time.sleep(0.4)
            key(VK_RETURN)
            log("pressed Enter in the search box")
        if int(time.time() - t) == 20:
            shot("s03_wait20")
        if sig_diff(before_list, region_sig(list_box)) > 4.0:
            changed = True
            break
    log("results appeared:", changed, f"after {time.time() - t:.1f}s")
    pause(3.0)
    shot("s03_results")
    go(row(3, 420))
    pause(2.0)


def s04_browse():
    """'FLAC lossless, tens of MB each': look down the format and size columns, scroll the results."""
    go(P(711, 262))
    pause(1.2)
    move(*P(711, 520), dur=1.6, curve=False)
    pause(1.0)
    go(P(828, 262))
    pause(1.0)
    move(*P(828, 520), dur=1.6, curve=False)
    pause(1.2)
    go(row(8, 420))
    wheel(-8, 0.45)
    pause(2.0)
    shot("s04_scrolled")
    wheel(-8, 0.45)
    pause(2.0)
    wheel(16, 0.2)
    pause(1.5)
    shot("s04_back_top")


def s05_play():
    """'double-click to play': double-click a row, watch the player bar at the bottom."""
    go(row(1), 0.7)
    dclick()
    log("double-clicked row 1")
    pause(6.0)
    shot("s05_play_6s")
    go(P(400, 645, ay="b"))
    pause(5.0)
    shot("s05_play_11s")
    go(P(700, 610, ay="b"))
    pause(4.0)
    shot("s05_play_15s")


def s06_context():
    """'right-click to download one song': right-click a row and keep the menu open."""
    go(row(4), 0.7)
    rclick()
    log("right-clicked row 4")
    pause(1.2)
    shot("s06_menu")
    pause(2.5)
    # click an empty spot of the status line in case Esc does not close the menu
    go(P(300, 598, ay="b"), 0.3)
    click()
    pause(1.0)
    shot("s06_after_menu")


def s07_batch():
    """'multi-select for batch download': tick several rows, press the download-ticked button, watch progress."""
    for i in (2, 3, 5):
        go(row(i, 32), 0.45)
        click()
        pause(0.9)
    shot("s07_ticked")
    pause(0.8)
    go(P(82, 134), 0.7)
    click()
    log("download-ticked clicked")
    for k in range(5):
        pause(4.0)
        shot(f"s07_dl_{(k + 1) * 4}s")
    ws = [(w["title"], w["cls"], w["rect"]) for w in windows() if w["title"]]
    log("windows now:", ws)


def s08_dlwindow():
    """'download speed': open the download window from the title bar and watch it."""
    go(P(920, 16, ax="r"), 0.7)
    click()
    log("title-bar download icon clicked")
    for k in range(4):
        pause(4.0)
        shot(f"s08_dlwin_{(k + 1) * 4}s")


def start_env():
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        for cls in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            h = u.FindWindowW(cls, None)
            if h:
                u.ShowWindow(h, 0)
    except Exception:
        traceback.print_exc()
    u.SetCursorPos(SW // 2 + 500, SH // 2 + 300)
    backdrop = subprocess.Popen([sys.executable, os.path.join(here, "backdrop.py")],
                                stdout=open(os.path.join(OUT, "backdrop.log"), "a"), stderr=subprocess.STDOUT)
    time.sleep(2.0)
    log("exe exists:", os.path.exists(APP_EXE), os.path.getsize(APP_EXE) if os.path.exists(APP_EXE) else 0)
    app = subprocess.Popen([APP_EXE], cwd=os.path.dirname(APP_EXE),
                           stdout=open(os.path.join(OUT, "app_stdout.log"), "a"), stderr=subprocess.STDOUT)
    t_app = time.time()
    w = None
    while time.time() - t_app < 60:
        time.sleep(1.0)
        w = refresh_win()
        if w or app.poll() is not None:
            break
    log("app running:", app.poll() is None, "window:", w)
    if not w:
        shot("no_window")
        log("all windows:", [(x["title"], x["cls"], x["rect"]) for x in windows() if x["title"]])
        return app, backdrop, False
    time.sleep(3.0)
    ww, wh = w["rect"][2] - w["rect"][0], w["rect"][3] - w["rect"][1]
    u.SetWindowPos(w["h"], 0, max(0, (SW - ww) // 2), max(0, (SH - wh) // 2), 0, 0, 0x0001 | 0x0004)
    time.sleep(1.2)
    u.SetForegroundWindow(w["h"])
    time.sleep(0.6)
    w = refresh_win()
    log("window rect:", w["rect"], "client origin/size:", (WIN["x"], WIN["y"], WIN["w"], WIN["h_"]), "cls:", w["cls"])
    return app, backdrop, True


def main():
    log("screen", SW, SH, "ffmpeg", os.path.basename(FF))
    me = os.getpid()
    for w in windows():
        if w["title"] and w["cls"] not in ("Progman", "Shell_TrayWnd", "WorkerW") and w["pid"] != me:
            try:
                u.ShowWindow(w["h"], 7)
            except Exception:
                pass
    app, backdrop, ok = start_env()
    HOLD[:] = [app, backdrop]
    if not ok:
        return
    shot("ready")
    try:
        b = (WIN["x"], WIN["y"], WIN["x"] + WIN["w"], WIN["y"] + WIN["h_"])
        grab(b).save(os.path.join(SHOTS, "00_window_only.png"))
    except Exception:
        traceback.print_exc()
    plan = [("s01_overview", s01_overview, 30), ("s02_sources", s02_sources, 40), ("s03_search", s03_search, 70),
            ("s04_browse", s04_browse, 50), ("s05_play", s05_play, 45), ("s06_context", s06_context, 30),
            ("s07_batch", s07_batch, 50), ("s08_dlwindow", s08_dlwindow, 40)]
    for name, fn, need in plan:
        if app.poll() is not None:
            log("app exited; stopping")
            break
        refresh_win()
        scene(name, fn, need)
    shot("end")


HOLD = [None, None]

if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
    finally:
        try:
            if R.p:
                R.stop()
        except Exception:
            pass
        with open(os.path.join(OUT, "results.json"), "w", encoding="utf-8") as f:
            json.dump({"results": RESULTS, "screen": [SW, SH], "win": {k: v for k, v in WIN.items() if k != "h"},
                       "elapsed": round(time.time() - T0, 1)}, f, indent=1)
        for p in HOLD:
            try:
                if p and p.poll() is None:
                    p.terminate()
            except Exception:
                pass
        log("done")
