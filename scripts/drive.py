"""Stage 2 driver: clean backdrop, start the app, operate its control panel with real mouse/keyboard
input, and record the screen scene by scene. Positions of controls come from the read-only helper in launch.py."""
import ctypes
import glob
import json
import math
import os
import random
import re
import subprocess
import sys
import threading
import time
import traceback
from ctypes import wintypes

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

import mss
from PIL import Image, ImageStat
import imageio_ffmpeg

OUT = os.path.abspath("out")
SHOTS = os.path.join(OUT, "shots")
DUMPS = os.path.join(OUT, "dumps")
os.makedirs(SHOTS, exist_ok=True)
os.makedirs(DUMPS, exist_ok=True)
UI_DUMP = os.path.join(OUT, "ui_dump.json")
FF = imageio_ffmpeg.get_ffmpeg_exe()
u = ctypes.windll.user32
u.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
u.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_void_p]
SW, SH = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
T0 = time.time()
BUDGET = float(os.environ.get("DRIVE_BUDGET", "600"))  # do not start a new scene after this many seconds
random.seed(7)
REC = {"t0": None, "name": None}
SHOT_N = [0]
FREE = [1280, 90, SW - 60, SH - 90]
RESULTS = []
BENCH = {}


def log(*a):
    t = time.time()
    scene = f" {REC['name']}+{t - REC['t0']:.1f}" if REC["t0"] else ""
    print(f"[{t - T0:6.1f}{scene}]", *a, flush=True)


def left():
    return BUDGET - (time.time() - T0)


# ---------- windows ----------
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


def panel_window():
    for w in windows():
        if "Control Panel" in w["title"] and "Swarm" in w["title"]:
            return w
    return None


def dialogs():
    return [w for w in windows() if w["cls"] == "#32770" and (w["rect"][2] - w["rect"][0]) > 80]


# ---------- screenshots ----------
def shot(name):
    SHOT_N[0] += 1
    fn = os.path.join(SHOTS, f"{SHOT_N[0]:02d}_{name}.jpg")
    try:
        with mss.mss() as s:
            img = s.grab(s.monitors[0])
            im = Image.frombytes("RGB", img.size, img.bgra, "raw", "BGRX")
            im.save(fn, quality=82)
        log("shot", os.path.basename(fn))
    except Exception as exc:
        log("shot failed", name, repr(exc))


def shot_during(fn, name, delay=0.25):
    th = threading.Thread(target=fn)
    th.start()
    time.sleep(delay)
    shot(name)
    th.join()


# ---------- input ----------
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


def wheel(notches):
    d = 120 if notches > 0 else -120  # positive = up
    for _ in range(abs(int(notches))):
        u.mouse_event(0x0800, 0, 0, d & 0xFFFFFFFF, None)
        time.sleep(0.03)


def key(vk, hold=0.06):
    u.keybd_event(vk, 0, 0, None)
    time.sleep(hold)
    u.keybd_event(vk, 0, 2, None)


def hotkey(vks, hold=0.3):
    for v in vks:
        u.keybd_event(v, 0, 0, None)
        time.sleep(0.04)
    time.sleep(hold)
    for v in reversed(vks):
        u.keybd_event(v, 0, 2, None)
        time.sleep(0.04)


VK_RETURN, VK_ESC, VK_DOWN = 0x0D, 0x1B, 0x28


def pause(s=1.5):
    time.sleep(s)


# ---------- free-area mouse motion ----------
def rnd_free(region=None):
    r = region or FREE
    return random.randint(r[0], r[2]), random.randint(r[1], r[3])


def wander(seconds, region=None, speed=1.0):
    end = time.time() + seconds
    while time.time() < end:
        x, y = rnd_free(region)
        x0, y0 = pos()
        d = math.hypot(x - x0, y - y0)
        move(x, y, dur=max(0.3, (0.2 + d / 1100.0) / speed))
        time.sleep(random.uniform(0.08, 0.3))


def sweeps(n, region=None):
    r = region or FREE
    side = 0
    for i in range(n):
        x = r[2] if side == 0 else r[0]
        y = random.randint(r[1], r[3])
        d = math.hypot(x - pos()[0], y - pos()[1])
        move(x, y, dur=max(0.26, d / 2300.0))
        side ^= 1
        time.sleep(random.uniform(0.05, 0.18))


def circles(turns=2.0, radius=None, period=0.75, region=None):
    r = region or FREE
    cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
    rad = radius or min(210, (r[2] - r[0]) / 2 - 20)
    move(cx + rad, cy)
    t_start = time.perf_counter()
    while True:
        t = (time.perf_counter() - t_start) / period
        if t >= turns:
            break
        a = 2 * math.pi * t
        u.SetCursorPos(int(cx + rad * math.cos(a)), int(cy + rad * math.sin(a) * 0.8))
        time.sleep(0.006)


def to_free_center(region=None):
    r = region or FREE
    move((r[0] + r[2]) // 2, (r[1] + r[3]) // 2)


# ---------- UI dump ----------
def dump(timeout=3.0):
    req = UI_DUMP + ".req"
    try:
        with open(req, "w") as f:
            f.write("1")
    except Exception:
        return None
    end = time.time() + timeout
    while time.time() < end:
        if not os.path.exists(req):
            try:
                with open(UI_DUMP, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                time.sleep(0.05)
        time.sleep(0.04)
    try:
        os.remove(req)
    except Exception:
        pass
    return None


def W(d):
    return [e for e in d["widgets"] if "Control Panel" in (e.get("top") or "")]


def sel(cls, text, pick=None):
    def f(d):
        m = [e for e in W(d) if e["cls"] == cls and e.get("text") == text]
        if not m:
            return None
        if pick == "top":
            m.sort(key=lambda e: e["rect"][1])
        return m[0]
    return f


def sel_combo(label):
    def f(d):
        labs = [e for e in W(d) if e["cls"] == "CTkLabel" and e.get("text") == label]
        combos = [e for e in W(d) if e["cls"] == "CTkComboBox"]
        best = None
        for l in labs:
            lcy = (l["rect"][1] + l["rect"][3]) / 2
            for c in combos:
                ccy = (c["rect"][1] + c["rect"][3]) / 2
                if abs(ccy - lcy) < 18 and c["rect"][0] >= l["rect"][0]:
                    dist = c["rect"][0] - l["rect"][2]
                    if best is None or dist < best[0]:
                        best = (dist, c)
        return best[1] if best else None
    return f


def pt_of(e):
    x0, y0, x1, y1 = e["rect"]
    cy = (y0 + y1) // 2
    if e["cls"] == "CTkCheckBox":
        return x0 + 13, cy
    if e["cls"] == "CTkComboBox":
        return x1 - 15, cy
    return (x0 + x1) // 2, cy


def reveal(selector, what=""):
    """Scroll (mouse wheel / scrollbar drag) until the control is inside the visible area. Returns its entry."""
    last = None
    for attempt in range(8):
        d = dump()
        if d is None:
            log("reveal: no dump", what)
            return None
        e = selector(d)
        if e is None:
            log("reveal: not found", what)
            return None
        px, py = pt_of(e)
        vv = e.get("vview") or e["clip"]
        hv = e.get("hview") or e["clip"]
        if last == (px, py):
            # scrolling changed nothing (end of the scroll range): accept if the point is on screen at all
            if vv[1] + 3 <= py <= vv[3] - 3 and hv[0] + 3 <= px <= hv[2] - 3:
                return e
            log("reveal: cannot bring into view", what, (px, py), vv, hv)
            return None
        last = (px, py)
        if not (vv[1] + 16 <= py <= vv[3] - 16) and e.get("vview"):
            mid = (vv[1] + vv[3]) / 2
            n = int(round((py - mid) / 20.0))
            n = max(-45, min(45, n))
            if n == 0:
                n = 1 if py > mid else -1
            hx, hy = vv[2] - 36, int(mid)
            if math.hypot(pos()[0] - hx, pos()[1] - hy) > 30:
                move(hx, hy)
                time.sleep(0.25)
            wheel(-n)
            time.sleep(0.45)
            continue
        if not (hv[0] + 12 <= px <= hv[2] - 12) and e.get("hview") and e.get("hsb"):
            sb = e["hsb"]
            lo, hi = sb["get"][0], sb["get"][1]
            sx0, sy0, sx1, sy1 = sb["rect"]
            trough = max(10, (sx1 - sx0) - 34)
            tx = sx0 + 17 + (lo + hi) / 2 * trough
            ty = (sy0 + sy1) // 2
            content_w = (hv[2] - hv[0]) / max(0.05, (hi - lo))
            dx = (px - (hv[0] + hv[2]) / 2) / content_w * trough
            dx = max(-lo * trough, min((1 - hi) * trough, dx))
            log(f"reveal: hscroll drag {dx:.0f}px for", what)
            if abs(dx) < 2:
                return e
            move(int(tx), ty)
            time.sleep(0.25)
            u.mouse_event(0x0002, 0, 0, 0, None)
            time.sleep(0.12)
            move(int(tx + dx), ty, dur=0.7, curve=False)
            time.sleep(0.12)
            u.mouse_event(0x0004, 0, 0, 0, None)
            time.sleep(0.45)
            continue
        return e
    log("reveal: gave up", what)
    return None


def close_dialogs(tag=""):
    ds = dialogs()
    if ds:
        log("dialog present:", [(w["title"], w["rect"]) for w in ds])
        pause(1.3)
        shot("dialog_" + tag)
        r = ds[0]["rect"]
        move(r[2] - 61, r[3] - 29)
        time.sleep(0.4)
        click()
        time.sleep(0.7)
        if dialogs():
            log("dialog still present after Enter; trying again")
            key(VK_RETURN)
            time.sleep(0.7)
        return True
    return False


def click_ctrl(cls, text, pick=None, after=0.6, before=0.35):
    e = reveal(sel(cls, text, pick), f"{cls}:{text}")
    if e is None:
        return False
    x, y = pt_of(e)
    move(x, y)
    time.sleep(before)
    click()
    time.sleep(after)
    log("clicked", cls, repr(text), (x, y))
    return True


def set_check(text, want=True):
    s = sel("CTkCheckBox", text)
    e = reveal(s, "check:" + text)
    if e is None:
        return False
    x, y = pt_of(e)
    move(x, y)
    time.sleep(0.3)
    if bool(e.get("val")) != want:
        click()
        time.sleep(0.45)
        d = dump()
        e2 = s(d) if d else None
        ok = e2 is not None and bool(e2.get("val")) == want
        log("checkbox", repr(text), "->", want, "ok" if ok else "NOT CONFIRMED")
        return ok
    log("checkbox", repr(text), "already", want)
    return True


def menu_item_h(e, n):
    """Measure the open drop-down list height from the screen to estimate the height of one item."""
    try:
        x, y = e["rect"][0] + 8, e["rect"][3] + 7
        with mss.mss() as m:
            g = m.grab({"left": x, "top": y, "width": 1, "height": min(600, SH - y - 1)})
        im = Image.frombytes("RGB", g.size, g.bgra, "raw", "BGRX")
        first = im.getpixel((0, 0))
        h = 0
        while h < im.size[1] and im.getpixel((0, h)) == first:
            h += 1
        ih = (h + 4) / max(1, n)
        log(f"menu scan: colour={first} run={h}px items={n} item_h~{ih:.1f}")
        return ih if 15 <= ih <= 40 else 22.0
    except Exception as exc:
        log("menu scan failed", repr(exc))
        return 22.0


def choose(label, option, hold_open=1.0, shot_name=None, mouse_first=False):
    s = sel_combo(label)
    e = reveal(s, "combo:" + label)
    if e is None:
        return False
    vals = e.get("values") or []
    if option not in vals:
        log("combo", label, "option missing", option, vals)
        return False
    idx = vals.index(option)
    old = e.get("val")
    presses = idx + 1
    for attempt in range(4):
        x, y = pt_of(e)
        move(x - 90, y + 4)
        time.sleep(0.15)
        move(x, y, dur=0.35)
        time.sleep(0.3)
        click()
        time.sleep(hold_open)
        ih = menu_item_h(e, len(vals))
        if shot_name and attempt == 0:
            shot(shot_name)
        use_mouse = (mouse_first and attempt == 0) or attempt == 3
        if not use_mouse:
            for _ in range(max(1, presses)):
                key(VK_DOWN)
                time.sleep(0.2)
            time.sleep(0.45)
            key(VK_RETURN)
        else:
            ix = e["rect"][0] + 30
            top = e["rect"][3] + 5
            if mouse_first and len(vals) > 4:
                move(ix, int(top + ih * 0.5), dur=0.5, curve=False)
                time.sleep(0.3)
                move(ix, int(top + ih * (len(vals) - 0.5)), dur=1.5, curve=False)
                time.sleep(0.5)
            move(ix, int(top + ih * idx + ih / 2), dur=0.7, curve=False)
            time.sleep(0.5)
            click()
        time.sleep(0.6)
        d = dump()
        if d is None:
            key(VK_ESC)
            time.sleep(0.4)
            d = dump()
        e2 = s(d) if d else None
        got = e2.get("val") if e2 else None
        if got == option:
            log("combo", repr(label), "=", repr(option), f"(attempt {attempt + 1}, {'mouse' if use_mouse else 'keys'})")
            return True
        log("combo", repr(label), "wanted", repr(option), "got", repr(got), f"(attempt {attempt + 1})")
        if attempt == 0 and got in vals and got != old:
            presses = max(1, presses + (idx - vals.index(got)))
        if e2:
            e = e2
    return False


def nav(tab):
    ok = click_ctrl("CTkButton", tab, after=0.9)
    d = dump()
    if d:
        fn = os.path.join(DUMPS, re.sub(r"[^A-Za-z]+", "_", tab) + ".json")
        if not os.path.exists(fn):
            with open(fn, "w", encoding="utf-8") as f:
                json.dump(d, f)
    return ok


def state():
    d = dump()
    return d["state"] if d else {}


def scroll_browse(down=14, up=0):
    d = dump()
    vv = None
    if d:
        for e in W(d):
            if e.get("vview"):
                vv = e["vview"]
                break
    if not vv:
        return
    move(vv[2] - 36, int((vv[1] + vv[3]) / 2))
    time.sleep(0.4)
    for _ in range(down):
        wheel(-1)
        time.sleep(0.07)
    time.sleep(1.0)
    for _ in range(up):
        wheel(1)
        time.sleep(0.07)
    time.sleep(0.6)


# ---------- recorder ----------
MODE = {"m": "gdigrab"}


def rec_cmd(path, mode, seconds=None):
    enc = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "21", "-pix_fmt", "yuv420p", path]
    t = ["-t", str(seconds)] if seconds else []
    if mode == "ddagrab":
        return [FF, "-y", "-filter_complex", "ddagrab=output_idx=0:framerate=30:draw_mouse=1,hwdownload,format=bgra"] + t + enc
    return [FF, "-y", "-f", "gdigrab", "-framerate", "30", "-draw_mouse", "1", "-i", "desktop"] + t + enc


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
        self.p = subprocess.Popen(rec_cmd(self.path, MODE["m"]), stdin=subprocess.PIPE, stdout=self.logf,
                                  stderr=subprocess.STDOUT)
        time.sleep(1.3)
        REC["t0"], REC["name"] = time.time() - 0.5, name
        log("recording started", MODE["m"])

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
        RESULTS.append({"file": name + ".mp4", "frames": fr, "dur": du, "fps": round(fps, 2), "size": size,
                        "mode": MODE["m"]})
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
        try:
            key(VK_ESC)
            close_dialogs("err")
        except Exception:
            pass
    finally:
        R.stop()
        try:
            close_dialogs("after_" + name)
        except Exception:
            pass


def log_frames(path):
    try:
        txt = open(path, "r", errors="ignore").read()
        fr = re.findall(r"frame=\s*(\d+)", txt)
        return int(fr[-1]) if fr else 0
    except Exception:
        return 0


def bench():
    """Measure capture speed at the current screen size. Returns encoded fps."""
    tag = f"{SW}x{SH}"
    out = {}
    tests = [("null30", ["-f", "gdigrab", "-framerate", "30", "-draw_mouse", "1", "-i", "desktop", "-t", "3", "-f", "null", "-"]),
             ("null60", ["-f", "gdigrab", "-framerate", "60", "-draw_mouse", "1", "-i", "desktop", "-t", "3", "-f", "null", "-"])]
    for name, args in tests:
        lf = os.path.join(OUT, f"bench_{tag}_{name}.log")
        try:
            with open(lf, "w") as f:
                p = subprocess.Popen([FF, "-y"] + args, stdin=subprocess.PIPE, stdout=f, stderr=subprocess.STDOUT)
                time.sleep(0.5)
                wander(2.6)
                try:
                    p.wait(timeout=12)
                except Exception:
                    p.terminate()
            out[name] = log_frames(lf) / 3.0
        except Exception as exc:
            log("bench failed", name, repr(exc))
    path = os.path.join(OUT, f"bench_{tag}_x264.mp4")
    fps = 0.0
    try:
        with open(os.path.join(OUT, f"bench_{tag}_x264.log"), "w") as f:
            p = subprocess.Popen(rec_cmd(path, "gdigrab", seconds=4), stdin=subprocess.PIPE, stdout=f, stderr=subprocess.STDOUT)
            time.sleep(0.6)
            wander(3.5)
            try:
                p.wait(timeout=15)
            except Exception:
                p.terminate()
        fr, du, fps = probe(path)
        out["x264"] = fps
    except Exception as exc:
        log("bench failed x264", repr(exc))
    log(f"bench {tag}:", {k: round(v, 2) for k, v in out.items()})
    BENCH[tag] = {k: round(v, 2) for k, v in out.items()}
    return fps


# ---------- scenes ----------
EFFECTS = ["Motion Trail", "Speed Glow", "Motion Streak", "Spark Particles", "Ripple Burst", "Comet Tail",
           "Speed Lines", "Magnetic Orbit"]


def s01_swarm():
    nav("Swarm")
    pause(1.2)
    click_ctrl("CTkButton", "Resume Swarm")
    log("state", state())
    pause(1.0)
    to_free_center()
    pause(0.8)
    shot_during(lambda: wander(4.5), "s01_swarm_a", 2.0)
    shot_during(lambda: sweeps(4), "s01_swarm_b", 0.8)
    wander(3.0, speed=0.7)
    shot("s01_swarm_c")
    pause(1.0)
    click_ctrl("CTkButton", "Pause Swarm")
    log("state", state())
    shot("s01_paused")


def s02_dashboard():
    nav("Dashboard")
    pause(1.5)
    d = dump()
    if d:
        for name in ("Show Fake Cursors", "Mirror Mode", "Runtime HUD"):
            e = sel("CTkCheckBox", name)(d)
            if e:
                move(*pt_of(e))
                pause(0.7)
    pause(1.0)
    shot("s02_dashboard")
    scroll_browse(down=8, up=8)


def s03_movement():
    nav("Movement")
    pause(1.2)
    shot("s03_movement_tab")
    set_check("Enable Movement Effects", True)
    pause(0.6)
    for name in EFFECTS:
        set_check(name, True)
        pause(0.45)
    shot("s03_checked")
    pause(0.8)
    click_ctrl("CTkButton", "Apply Movement Settings", after=1.0)
    close_dialogs("s03_apply")
    shot("s03_applied")
    log("state", state())
    to_free_center()
    pause(1.0)
    wander(3.0, speed=0.8)
    shot_during(lambda: sweeps(5), "s03_fx_sweep1", 0.9)
    shot_during(lambda: circles(3.0), "s03_fx_circle", 1.2)
    shot_during(lambda: sweeps(5), "s03_fx_sweep2", 1.3)
    wander(2.5)
    shot("s03_fx_end")


def s04_click():
    nav("Movement")
    set_check("Click Effects", True)
    pause(0.6)
    click_ctrl("CTkButton", "Click Effects", after=1.0)
    shot("s04_click_tab")
    set_check("Enable left-click effect", True)
    first = True
    for style in ["Ripple", "Burst Ring", "Sparks", "Ripple + Sparks"]:
        if left() < 5:
            break
        choose("Click effect style:", style, hold_open=1.3 if first else 0.8,
               shot_name="s04_menu_open" if first else None)
        first = False
        pause(0.6)
        click_ctrl("CTkButton", "Apply Movement Settings", after=0.8)
        close_dialogs("s04_apply")
        st = state()
        log("state click", st.get("CLICK_EFFECTS_ENABLED"), st.get("CLICK_EFFECT_STYLE"))
        tag = re.sub(r"[^A-Za-z]+", "", style)
        for i in range(3):
            x, y = rnd_free([FREE[0] + 80, FREE[1] + 120, FREE[2] - 80, FREE[3] - 120])
            move(x, y, dur=0.7)
            pause(0.7)
            click()
            time.sleep(0.16)
            if i < 2:
                shot(f"s04_{tag}_{i}")
            pause(0.9)


def s05_idle():
    nav("Cursor Lab")
    pause(1.2)
    shot("s05_lab_tab")
    set_check("Enable idle effects", True)
    pause(0.5)
    choose("Idle effect style:", "Glow Ring", hold_open=1.2, shot_name="s05_menu_open")
    pause(0.5)
    set_check("Enable neon glow colors", True)
    pause(0.5)
    click_ctrl("CTkButton", "Apply Cursor Lab", after=1.0)
    close_dialogs("s05_apply")
    log("state", state())
    shot("s05_applied")
    to_free_center()
    for i in range(4):
        time.sleep(1.45 if i == 0 else 0.42)
        shot(f"s05_idle_{i}")
    pause(2.5)
    wander(1.5)
    pause(3.0)
    shot("s05_idle_again")


def s06_tint():
    nav("Cursor Lab")
    pause(0.8)
    set_check("Enable cursor tint", True)
    pause(0.5)
    choose("Tint style:", "Multi-Colour Neon Preset", hold_open=1.0, shot_name="s06_style_menu")
    pause(0.5)
    set_check("Bright neon tint", True)
    pause(0.5)
    click_ctrl("CTkButton", "Apply Cursor Lab", after=1.0)
    close_dialogs("s06_apply")
    log("state", state())
    to_free_center()
    pause(1.2)
    shot("s06_tint_default")
    wander(2.5, speed=0.8)
    for preset in ["Lava Circuit", "Toxic Plasma"]:
        if left() < 5:
            break
        choose("Multi-colour preset:", preset, hold_open=1.2, shot_name="s06_preset_menu" if preset == "Lava Circuit" else None)
        pause(0.5)
        click_ctrl("CTkButton", "Apply Cursor Lab", after=1.0)
        close_dialogs("s06_apply2")
        to_free_center()
        pause(1.2)
        shot("s06_tint_" + preset.split()[0])
        wander(2.0, speed=0.8)
    nav("Swarm")
    pause(0.6)
    click_ctrl("CTkButton", "Resume Swarm")
    log("state", state())
    to_free_center()
    shot_during(lambda: wander(4.0), "s06_swarm_tinted_a", 2.0)
    shot_during(lambda: sweeps(4), "s06_swarm_tinted_b", 0.9)
    pause(1.0)
    shot("s06_swarm_tinted_c")
    click_ctrl("CTkButton", "Pause Swarm")
    pause(0.8)


def s07_themes():
    nav("Presets & Themes")
    pause(1.2)
    shot("s07_tab_top")
    reveal(sel("CTkButton", "Save Current Theme"), "themes section")
    pause(1.2)
    shot("s07_themes_section")
    choose("Theme Slot:", "3", hold_open=1.0, shot_name="s07_slot_menu", mouse_first=True)
    pause(1.0)
    click_ctrl("CTkButton", "Save Current Theme", after=1.2)
    close_dialogs("s07_saved")
    pause(0.8)
    shot("s07_after_save")
    choose("Theme Slot:", "7", hold_open=1.0, mouse_first=True)
    pause(1.0)
    choose("Theme Slot:", "3", hold_open=1.0, mouse_first=True)
    pause(0.6)
    click_ctrl("CTkButton", "Load Theme", after=1.2)
    close_dialogs("s07_load")
    shot("s07_after_load")
    log("state", state())
    to_free_center()
    wander(2.5)


def s08_browse():
    for tab in ["Cursor", "Mirror", "Performance", "Safety"]:
        if left() < 5:
            break
        nav(tab)
        pause(1.3)
        shot("s08_" + tab)
        scroll_browse(down=12, up=0)
        pause(0.6)


def s09_browse2():
    nav("Dashboard")
    pause(1.5)
    scroll_browse(down=8, up=8)
    nav("Swarm")
    pause(1.2)
    scroll_browse(down=16, up=0)
    shot("s09_swarm_tab_bottom")
    nav("Presets & Themes")
    pause(1.2)
    scroll_browse(down=20, up=0)
    pause(0.6)
    scroll_browse(down=20, up=0)
    shot("s09_presets_bottom")
    nav("Dashboard")
    pause(1.0)


def s10_fullscreen():
    full = [80, 90, SW - 80, SH - 90]
    nav("Dashboard")
    pause(1.0)
    set_check("Pause Swarm", False)
    log("state", state())
    to_free_center()
    wander(2.5)
    shot("s10_dashboard_swarm_on")
    click_ctrl("CTkButton", "Hide Panel", pick="top", after=1.2)
    move(SW // 2, SH // 2)
    pause(1.0)
    shot("s10_full_a")
    shot_during(lambda: wander(4.0, region=full), "s10_full_b", 2.0)
    shot_during(lambda: sweeps(4, region=full), "s10_full_c", 0.9)
    shot_during(lambda: circles(2.5, radius=300, region=full), "s10_full_d", 1.0)
    for _ in range(2):
        x, y = rnd_free(full)
        move(x, y)
        pause(0.5)
        click()
        pause(0.8)
    pause(1.0)
    hotkey([0x11, 0x12, 0x43])
    time.sleep(1.2)
    pw = panel_window()
    log("panel after hotkey:", pw["rect"] if pw else None)
    if not pw:
        d = dump()
        if d:
            tops = [e for e in d["widgets"] if e["cls"] in ("Toplevel", "CTkToplevel") and "Control Panel" not in (e.get("top") or "")]
            log("other toplevels:", [(e["top"], e["rect"]) for e in tops])
            for e in tops:
                r = e["rect"]
                if 20 < (r[2] - r[0]) < 200:
                    move((r[0] + r[2]) // 2, (r[1] + r[3]) // 2)
                    pause(0.4)
                    click()
                    time.sleep(1.2)
                    break
        log("panel after bubble click:", bool(panel_window()))
    shot("s10_panel_back")


# ---------- main ----------
def set_res(w, h):
    global SW, SH
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-Command", f"Set-DisplayResolution -Width {w} -Height {h} -Force"],
                           capture_output=True, text=True, timeout=60)
        log("set_res", w, h, "rc", p.returncode, (p.stdout + p.stderr).strip()[:200])
    except Exception as exc:
        log("set_res failed", repr(exc))
    time.sleep(3.0)
    SW, SH = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    FREE[:] = [1280, 90, SW - 60, SH - 90]
    log("screen now", SW, SH)


def start_env():
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        for cls in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            h = u.FindWindowW(cls, None)
            if h:
                u.ShowWindow(h, 0)
    except Exception:
        traceback.print_exc()
    u.SetCursorPos(SW // 2 + 300, SH // 2)
    backdrop = subprocess.Popen([sys.executable, os.path.join(here, "backdrop.py")],
                                stdout=open(os.path.join(OUT, "backdrop.log"), "a"), stderr=subprocess.STDOUT)
    time.sleep(2.0)
    src = sorted(glob.glob("app/src/cursor_swarm_v*.py"))
    log("sources:", src)
    env = dict(os.environ, UI_DUMP=UI_DUMP)
    app = subprocess.Popen([sys.executable, os.path.join(here, "launch.py"), os.path.abspath(src[-1])],
                           stdout=open(os.path.join(OUT, "app_stdout.log"), "a"), stderr=subprocess.STDOUT, env=env)
    t_app = time.time()
    pw = None
    while time.time() - t_app < 45:
        time.sleep(1.0)
        pw = panel_window()
        if pw or app.poll() is not None:
            break
    log("app running:", app.poll() is None, "panel:", pw)
    if not pw:
        shot("no_panel")
        return app, backdrop, t_app, False
    time.sleep(1.5)
    # make the panel larger (same as a user dragging the window edge) so fewer controls are scrolled out of view
    pw_w, pw_h = min(1180, SW - 700), min(1010, SH - 60)
    u.SetWindowPos(pw["h"], 0, 36, 24, pw_w, pw_h, 0x0004 | 0x0010)
    time.sleep(1.2)
    pw = panel_window()
    log("panel after resize:", pw["rect"] if pw else None)
    if pw:
        FREE[0] = min(SW - 420, pw["rect"][2] + 70)
    log("free area:", FREE)
    d = dump(6.0)
    log("dump ok:", d is not None, "widgets:", len(d["widgets"]) if d else 0)
    return app, backdrop, t_app, d is not None


def stop_env(app, backdrop):
    for p in (app, backdrop):
        try:
            if p and p.poll() is None:
                p.terminate()
                p.wait(timeout=10)
        except Exception:
            pass
    time.sleep(1.0)


def main():
    log("screen", SW, SH, "ffmpeg", os.path.basename(FF))
    me = os.getpid()
    for w in windows():
        if w["title"] and w["cls"] not in ("Progman", "Shell_TrayWnd", "WorkerW") and w["pid"] != me:
            try:
                u.ShowWindow(w["h"], 7)
            except Exception:
                pass
    if SW < 1500:
        set_res(1920, 1080)
    app, backdrop, t_app, ok = start_env()
    HOLD[:] = [app, backdrop]
    if not ok:
        shot("no_dump")
        return
    fps = bench()
    if SW < 1900 and fps < float(os.environ.get("MIN_FPS", "26")):
        log(f"smaller screen gives only {fps:.1f} fps; going back to 1920x1080")
        stop_env(app, backdrop)
        set_res(1920, 1080)
        app, backdrop, t_app, ok = start_env()
        HOLD[:] = [app, backdrop]
        if not ok:
            shot("no_dump")
            return
        bench()
    wait = 27 - (time.time() - t_app)
    if wait > 0:
        time.sleep(wait)
    shot("ready")
    only = [s for s in os.environ.get("SCENES", "").split(",") if s]
    plan = [("s02_dashboard", s02_dashboard, 30), ("s08_browse", s08_browse, 50), ("s09_browse2", s09_browse2, 45),
            ("s01_swarm", s01_swarm, 40), ("s03_movement", s03_movement, 70), ("s04_click", s04_click, 90),
            ("s05_idle", s05_idle, 45), ("s06_tint", s06_tint, 80), ("s07_themes", s07_themes, 55),
            ("s10_fullscreen", s10_fullscreen, 35)]
    for name, fn, need in plan:
        if only and name not in only:
            continue
        if app.poll() is not None:
            log("app exited; stopping")
            break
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
            json.dump({"results": RESULTS, "bench": BENCH, "screen": [SW, SH], "elapsed": round(time.time() - T0, 1), "mode": MODE["m"]}, f, indent=1)
        for p in HOLD:
            try:
                if p and p.poll() is None:
                    p.terminate()
            except Exception:
                pass
        try:
            for fn in (UI_DUMP, UI_DUMP + ".req", UI_DUMP + ".tmp"):
                if os.path.exists(fn):
                    os.remove(fn)
        except Exception:
            pass
        log("done")
