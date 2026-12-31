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
APP_DIR = r"C:\Paw\app"
APP_NAME = "PawCursor.exe"
WIN = {"h": None, "x": 0, "y": 0, "w": 984, "h_": 650}
BASE_W, BASE_H = 984.0, 650.0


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



def APP_PIDS():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq " + APP_NAME, "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=20).stdout
        return {int(x.split('","')[1]) for x in out.splitlines() if x.lower().startswith('"pawcursor')}
    except Exception:
        return set()


def app_windows():
    pids = APP_PIDS()
    return [w for w in windows() if w["pid"] in pids]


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


def mdown():
    u.mouse_event(0x0002, 0, 0, 0, None)


def mup():
    u.mouse_event(0x0004, 0, 0, 0, None)


def mclick_mid(hold=0.09):
    u.mouse_event(0x0020, 0, 0, 0, None)
    time.sleep(hold)
    u.mouse_event(0x0040, 0, 0, 0, None)


def alt_p():
    u.keybd_event(0x12, 0, 0, None)
    time.sleep(0.08)
    u.keybd_event(0x50, 0, 0, None)
    time.sleep(0.08)
    u.keybd_event(0x50, 0, 2, None)
    time.sleep(0.05)
    u.keybd_event(0x12, 0, 2, None)


def pause(s=1.5):
    time.sleep(s)


def studio():
    """The control panel: the app window that is clearly smaller than the screen but big enough to be a panel."""
    best = None
    for w in app_windows():
        r = w["rect"]
        ww, wh = r[2] - r[0], r[3] - r[1]
        if 600 <= ww < SW - 40 and 400 <= wh < SH - 20:
            if not best or ww * wh > (best["rect"][2] - best["rect"][0]) * (best["rect"][3] - best["rect"][1]):
                best = w
    if best:
        c = wintypes.RECT()
        u.GetClientRect(best["h"], ctypes.byref(c))
        o = wintypes.POINT(0, 0)
        u.ClientToScreen(best["h"], ctypes.byref(o))
        WIN.update(h=best["h"], x=o.x, y=o.y, w=c.right, h_=c.bottom)
    return best


def SP(bx, by):
    """Point given in the 984x650 layout of the panel -> screen."""
    return WIN["x"] + bx / BASE_W * WIN["w"], WIN["y"] + by / BASE_H * WIN["h_"]


def go(pt, before=0.4):
    move(pt[0], pt[1])
    time.sleep(before)


def tap(bx, by, hold=1.2):
    go(SP(bx, by))
    click()
    time.sleep(hold)


def open_studio(center=True):
    w = studio()
    if not w:
        alt_p()
        t = time.time()
        while time.time() - t < 8 and not w:
            time.sleep(0.4)
            w = studio()
    if w and center:
        ww, wh = w["rect"][2] - w["rect"][0], w["rect"][3] - w["rect"][1]
        u.SetWindowPos(w["h"], 0, max(0, (SW - ww) // 2), max(0, (SH - wh) // 2), 0, 0, 0x0001 | 0x0004)
        time.sleep(0.5)
        w = studio()
    log("studio:", w and (w["title"], w["cls"], w["rect"]), "client:", (WIN["x"], WIN["y"], WIN["w"], WIN["h_"]))
    return w


def close_studio():
    if studio():
        alt_p()
        t = time.time()
        while time.time() - t < 6 and studio():
            time.sleep(0.3)
    log("studio closed:", not studio())


def dump_windows(tag):
    log(tag, "app windows:", [(w["title"], w["cls"], w["rect"]) for w in app_windows()])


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




R = Recorder()


def scene(name, fn, need=40):
    if left() < need:
        log("SKIP scene (time budget)", name)
        RESULTS.append({"file": name, "skipped": True})
        return
    try:
        R.start(name)
        pause(1.2)
        fn()
        pause(1.2)
    except Exception:
        log("scene error", name)
        traceback.print_exc()
    finally:
        R.stop()


CX, CY = SW // 2, SH // 2
SETTINGS = os.path.join(os.environ.get("LOCALAPPDATA", ""), "PawCursorFusion", "settings.txt")


class MOUSEKEYS(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwFlags", wintypes.DWORD), ("iMaxSpeed", wintypes.DWORD),
                ("iTimeToMaxSpeed", wintypes.DWORD), ("iCtrlSpeed", wintypes.DWORD),
                ("dwReserved1", wintypes.DWORD), ("dwReserved2", wintypes.DWORD)]


class CURSORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hCursor", ctypes.c_void_p),
                ("ptScreenPos", wintypes.POINT)]


def cursor_showing():
    ci = CURSORINFO()
    ci.cbSize = ctypes.sizeof(CURSORINFO)
    u.GetCursorInfo(ctypes.byref(ci))
    return ci.flags


def show_pointer():
    """A machine with no mouse attached keeps the pointer hidden; the Mouse Keys accessibility setting shows it."""
    log("pointer flags before:", cursor_showing())
    try:
        mk = MOUSEKEYS()
        mk.cbSize = ctypes.sizeof(MOUSEKEYS)
        u.SystemParametersInfoW(0x0036, mk.cbSize, ctypes.byref(mk), 0)
        mk.dwFlags |= 0x00000001 | 0x00000002
        if not (10 <= mk.iMaxSpeed <= 360):
            mk.iMaxSpeed = 40
        if not (1000 <= mk.iTimeToMaxSpeed <= 5000):
            mk.iTimeToMaxSpeed = 3000
        ok = u.SystemParametersInfoW(0x0037, mk.cbSize, ctypes.byref(mk), 0)
        time.sleep(1.0)
        log("mouse keys set:", ok, "pointer flags after:", cursor_showing())
    except Exception:
        traceback.print_exc()


def read_settings():
    try:
        with open(SETTINGS, encoding="utf-8-sig") as f:
            line = f.readline().strip()
        vals = [int(x) for x in line.split(",")]
        return vals
    except Exception as exc:
        log("settings read failed", repr(exc))
        return None


def lang_hide():
    v = read_settings()
    if not v or len(v) < 6:
        return None, None
    return v[4], v[5]


def foreground_pixels():
    """How many pixels differ from the plain backdrop (each backdrop row is one colour)."""
    try:
        img = grab().convert("L").resize((480, 270))
        px = img.load()
        n = 0
        for y in range(270):
            row = sorted(px[x, y] for x in range(480))
            med = row[240]
            n += sum(1 for x in range(480) if abs(px[x, y] - med) > 22)
        return n
    except Exception as exc:
        log("pixel check failed", repr(exc))
        return -1


def setup_language_and_capture():
    """Switch the interface to Simplified Chinese in the app's own settings page and turn off
    'hide from screenshots & recording', then confirm from the app's settings file."""
    method = "in-app settings page"
    if not open_studio():
        log("setup: studio did not open")
        return "none"
    pause(1.0)
    tap(888, 103, 1.5)                 # Settings tab
    shot("setup_settings_before")
    log("setup: settings before", read_settings())
    for by in (480, 470, 492):
        tap(466, by, 1.6)              # first language choice = Simplified Chinese
        l, h = lang_hide()
        log("setup: language click y", by, "-> lang", l, "hide", h)
        if l == 0:
            break
    shot("setup_lang")
    l, h = lang_hide()
    if h != 0:
        for bx in (685, 924):
            tap(bx, 391, 1.6)          # hide-from-capture row
            for _ in range(4):
                l, h = lang_hide()
                if h == 0:
                    break
                time.sleep(0.7)
            log("setup: capture-hide click x", bx, "-> lang", l, "hide", h)
            if h == 0:
                break
    shot("setup_hide_off")
    l, h = lang_hide()
    if l != 0 or h != 0:
        method = "settings file"
        log("setup: in-app clicks did not land (lang, hide) =", (l, h), "-> writing the two values in the settings file")
        subprocess.run(["taskkill", "/F", "/IM", APP_NAME], capture_output=True, timeout=20)
        time.sleep(2.0)
        v = read_settings()
        if v and len(v) >= 6:
            v[4], v[5] = 0, 0
            with open(SETTINGS, encoding="utf-8-sig") as f:
                rest = f.read().split("\n", 1)
            body = ",".join(str(x) for x in v) + ("\n" + rest[1] if len(rest) > 1 and rest[1].strip() else "")
            with open(SETTINGS, "w", encoding="utf-8") as f:
                f.write(body)
            log("setup: settings file now", read_settings())
        else:
            method = "failed"
        exe = HOLD_EXE[0]
        app = subprocess.Popen([exe], cwd=os.path.dirname(exe),
                               stdout=open(os.path.join(OUT, "app_stdout.log"), "a"), stderr=subprocess.STDOUT)
        HOLD[0] = app
        t = time.time()
        while time.time() - t < 40 and not app_windows():
            time.sleep(0.5)
        time.sleep(6.0)
        open_studio()
        tap(888, 103, 1.5)
        shot("setup_after_restart")
    log("setup: language/capture method =", method, "final (lang, hide) =", lang_hide())
    # a light-coloured cat shows best on the dark backdrop
    tap(482, 103, 1.5)                 # companions tab
    tap(619, 240, 1.8)                 # cat group
    shot("setup_cats_zh")
    tap(573, 315, 1.8)                 # orange cat
    tap(205, 573, 2.0)                 # use on desktop
    shot("setup_use_on_desktop")
    close_studio()
    pause(2.0)
    return method


def s01_follow():
    """Cat runs after the pointer: wide loops across the clean desktop."""
    pts = [(CX - 520, CY - 200), (CX + 380, CY - 240), (CX + 520, CY + 160), (CX - 60, CY + 240),
           (CX - 540, CY + 40), (CX - 100, CY - 120), (CX + 300, CY + 60)]
    for i, (x, y) in enumerate(pts):
        move(x, y, dur=1.3)
        pause(1.6)
        if i in (1, 4):
            shot(f"s01_follow{i}")
    pause(2.0)
    shot("s01_end")
    log("s01 foreground pixels", foreground_pixels())


def s02_click():
    """Click here and there: the cat paws where the click lands."""
    for i, (x, y) in enumerate([(CX - 300, CY - 120), (CX + 260, CY - 60), (CX + 120, CY + 200), (CX - 220, CY + 160)]):
        move(x, y, dur=1.0)
        pause(2.2)
        click()
        pause(0.35)
        shot(f"s02_paw{i}")
        pause(1.2)
        click()
        pause(0.9)
        click()
        pause(1.8)
    rclick()
    pause(1.6)
    key(VK_ESC)
    pause(1.0)
    shot("s02_end")


def s03_drag():
    """Press and hold the left button, then move: the cat pushes a yarn ball along."""
    for rnd in range(2):
        move(CX - 480, CY + 40, dur=1.0)
        pause(1.8)
        mdown()
        try:
            pause(0.4)
            move(CX - 100, CY - 160, dur=2.0)
            pause(0.5)
            shot(f"s03_drag{rnd}a")
            move(CX + 420, CY + 120, dur=2.2)
            pause(0.5)
            shot(f"s03_drag{rnd}b")
            move(CX + 60, CY + 240, dur=1.8)
            pause(0.8)
        finally:
            mup()
        pause(2.2)
    shot("s03_end")


def s04_wheel():
    """Roll the wheel over and over: the cat rolls."""
    move(CX + 40, CY - 20, dur=1.0)
    pause(2.5)
    for rnd in range(3):
        wheel(-10, 0.14)
        pause(0.25)
        shot(f"s04_wheel{rnd}")
        wheel(-10, 0.14)
        pause(1.8)
    wheel(10, 0.14)
    pause(2.5)
    shot("s04_end")


def s05_skins():
    """Open the panel, enter the cat group and try several coats."""
    if not open_studio():
        log("studio did not open")
        shot("s05_no_studio")
        return
    pause(1.5)
    shot("s05_studio")
    tap(482, 103)            # companions tab
    tap(619, 240, 1.8)       # cat group (no effect when the coats are already showing)
    shot("s05_cats")
    for i, (bx, by) in enumerate([(796, 315), (573, 418), (796, 418), (908, 418), (462, 520), (685, 520), (685, 315), (573, 315)]):
        tap(bx, by, 1.9)
        if i in (0, 2, 5, 7):
            shot(f"s05_coat{i}")
    go(SP(205, 250))
    pause(1.5)
    shot("s05_end")


def s06_pointer():
    """Pointer tab: pick toy pointers, finish on the dried fish, then play on the desktop."""
    if not open_studio():
        return
    tap(617, 103, 1.8)
    shot("s06_tab")
    for i, (bx, by) in enumerate([(825, 231), (825, 288), (545, 345), (825, 345), (545, 288)]):
        tap(bx, by, 2.0)     # laser dot, yarn ball, feather, toy mouse, dried fish
        shot(f"s06_pick{i}")
    go(SP(205, 250))
    pause(1.5)
    shot("s06_preview")
    close_studio()
    pause(1.5)
    for i, (x, y) in enumerate([(CX - 400, CY - 150), (CX + 380, CY - 80), (CX + 100, CY + 220), (CX - 300, CY + 120)]):
        move(x, y, dur=1.4)
        pause(1.5)
        if i == 1:
            shot("s06_desktop_fish")
    click()
    pause(1.5)
    shot("s06_desktop")
    pause(1.0)


def s07_actions():
    """Actions tab previews, then leave the pointer still on the desktop for idle moves."""
    if open_studio():
        tap(752, 103, 1.8)
        shot("s07_tab")
        spots = [(825, 283), (499, 393), (684, 393), (870, 393), (499, 459), (684, 459), (870, 459), (499, 525), (684, 525)]
        for i, (bx, by) in enumerate(spots):
            tap(bx, by, 2.5)
            shot(f"s07_act{i}")
        close_studio()
    pause(1.0)
    move(CX + 80, CY + 40, dur=1.2)
    pause(6.0)
    shot("s07_idle1")
    pause(6.0)
    shot("s07_idle2")
    pause(6.0)
    shot("s07_idle3")


HOLD_EXE = [None]


def start_env():
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        for cls in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            h = u.FindWindowW(cls, None)
            if h:
                u.ShowWindow(h, 0)
    except Exception:
        traceback.print_exc()
    u.SetCursorPos(CX, CY)
    backdrop = subprocess.Popen([sys.executable, os.path.join(here, "backdrop.py")],
                                stdout=open(os.path.join(OUT, "backdrop.log"), "a"), stderr=subprocess.STDOUT)
    time.sleep(2.0)
    exe = None
    for root, _dirs, files in os.walk(APP_DIR):
        if APP_NAME in files:
            exe = os.path.join(root, APP_NAME)
            break
    log("exe:", exe, os.path.getsize(exe) if exe else 0)
    HOLD_EXE[0] = exe
    if not exe:
        return None, backdrop, False
    app = subprocess.Popen([exe], cwd=os.path.dirname(exe),
                           stdout=open(os.path.join(OUT, "app_stdout.log"), "a"), stderr=subprocess.STDOUT)
    t_app = time.time()
    while time.time() - t_app < 40 and not app_windows():
        time.sleep(0.5)
    time.sleep(6.0)
    log("app pids:", APP_PIDS(), "after", round(time.time() - t_app, 1))
    dump_windows("start")
    shot("start")
    return app, backdrop, bool(APP_PIDS())


def main():
    log("screen", SW, SH, "ffmpeg", os.path.basename(FF))
    me = os.getpid()
    for w in windows():
        if w["title"] and w["cls"] not in ("Progman", "Shell_TrayWnd", "WorkerW") and w["pid"] != me:
            try:
                u.ShowWindow(w["h"], 7)
            except Exception:
                pass
    show_pointer()
    app, backdrop, ok = start_env()
    HOLD[:] = [app, backdrop]
    if not ok:
        shot("no_app")
        log("all windows:", [(x["title"], x["cls"], x["rect"]) for x in windows() if x["title"]])
        return
    if studio():
        open_studio()
        shot("first_studio")
    log("backdrop-only foreground pixels (panel open):", foreground_pixels())
    method = setup_language_and_capture()
    move(CX - 200, CY - 100, dur=1.0)
    pause(2.5)
    shot("desktop_ready")
    n = foreground_pixels()
    log("desktop foreground pixels after setup:", n, "(0 means the desktop cat is still not capturable)")
    log("pointer flags:", cursor_showing())
    dump_windows("ready")
    json.dump({"method": method, "lang_hide": lang_hide(), "desktop_pixels": n, "pointer_flags": cursor_showing()},
              open(os.path.join(OUT, "setup.json"), "w"))
    plan = [("s01_follow", s01_follow, 40), ("s02_click", s02_click, 45), ("s03_drag", s03_drag, 40),
            ("s04_wheel", s04_wheel, 35), ("s05_skins", s05_skins, 50), ("s06_pointer", s06_pointer, 60),
            ("s07_actions", s07_actions, 70)]
    for name, fn, need in plan:
        if not APP_PIDS():
            log("app exited; stopping")
            break
        scene(name, fn, need)
        dump_windows(name)
    shot("end")
    json.dump(RESULTS, open(os.path.join(OUT, "results.json"), "w"), indent=1)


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
        try:
            subprocess.run(["taskkill", "/F", "/IM", APP_NAME], capture_output=True, timeout=20)
        except Exception:
            pass
        for p in HOLD:
            try:
                if p and p.poll() is None:
                    p.terminate()
                    p.wait(timeout=10)
            except Exception:
                pass
