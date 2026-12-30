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
APP_EXE = r"C:\LX\lx-music-desktop.exe"
QUERY = "\u5468\u6770\u4f26"
WIN = {"h": None, "x": 0, "y": 0, "w": 1020, "h_": 670}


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
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq lx-music-desktop.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=20).stdout
        return {int(x.split('","')[1]) for x in out.splitlines() if x.startswith('"lx-music')}
    except Exception:
        return set()


def app_windows():
    return [w for w in windows() if w["pid"] in APP_PIDS() and w["cls"].startswith("Chrome_WidgetWin") and (w["rect"][2] - w["rect"][0]) > 500]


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
        try:
            dismiss_notice()
        except Exception:
            traceback.print_exc()
        R.start(name)
        pause(1.5)
        fn()
        pause(1.5)
    except Exception:
        log("scene error", name)
        traceback.print_exc()
    finally:
        R.stop()


# ---------- read-only helper: the app is a web-view window, element positions are read through its debugging port ----------
import urllib.request
import websocket

PORT = 9333
CDP = {"ws": None, "id": 0}


def cdp_connect():
    last = "no page"
    for _ in range(40):
        try:
            tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=3).read().decode("utf-8"))
            pages = [t for t in tabs if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
            if pages:
                log("pages:", [(t.get("title"), t.get("url")[:80]) for t in pages])
                CDP["ws"] = websocket.create_connection(pages[0]["webSocketDebuggerUrl"], timeout=15, suppress_origin=True)
                return True
        except Exception as exc:
            last = repr(exc)
        time.sleep(1.0)
    log("cdp connect failed", last)
    return False


def js(expr):
    """Evaluate a read-only expression in the page and return its JSON value."""
    try:
        CDP["id"] += 1
        i = CDP["id"]
        CDP["ws"].send(json.dumps({"id": i, "method": "Runtime.evaluate", "params": {"expression": "JSON.stringify(" + expr + ")", "returnByValue": True}}))
        while True:
            m = json.loads(CDP["ws"].recv())
            if m.get("id") == i:
                v = m.get("result", {}).get("result", {}).get("value")
                return json.loads(v) if v else None
    except Exception as exc:
        log("js failed", repr(exc), expr[:80])
        return None


FIND = r"""(function(t, exact, maxx){
  var best=null, all=document.querySelectorAll('button,a,li,label,span,p,h2,h3,dt,dd,div,input');
  for (var i=0;i<all.length;i++){ var el=all[i]; var s=(el.innerText||el.value||'').trim();
    if (!s) continue; if (exact ? s!==t : s.indexOf(t)!==0) continue;
    var r=el.getBoundingClientRect(); if (r.width<4||r.height<4) continue; if (maxx && r.left>maxx) continue;
    var a=r.width*r.height; if (!best||a<best.a) best={a:a,x:r.left,y:r.top,w:r.width,h:r.height,text:s.slice(0,40),tag:el.tagName,dis:!!el.disabled};
  } return best; })"""


def find(text, exact=False, maxx=0):
    for alt in text.split("|"):
        r = js(f"{FIND}({json.dumps(alt)}, {str(exact).lower()}, {maxx})")
        if r:
            return r
    return None


def view():
    return js("({w:innerWidth,h:innerHeight,dpr:devicePixelRatio,hash:location.hash})") or {"w": 1020, "h": 670, "dpr": 1, "hash": ""}


def scr(r, fx=0.5, fy=0.5):
    d = view().get("dpr", 1) or 1
    return int(WIN["x"] + (r["x"] + r["w"] * fx) * d), int(WIN["y"] + (r["y"] + r["h"] * fy) * d)


def WP(fx, fy):
    return int(WIN["x"] + WIN["w"] * fx), int(WIN["y"] + WIN["h_"] * fy)


def go(pt, before=0.45):
    move(pt[0], pt[1])
    time.sleep(before)


def bring(text, exact=False, maxx=0, tries=14):
    """Scroll with the real wheel until the element is inside the window; return its rect."""
    for _ in range(tries):
        r = find(text, exact, maxx)
        if not r:
            return None
        v = view()
        if r["y"] > v["h"] - 110:
            wheel(-2, 0.18)
        elif r["y"] < 70:
            wheel(2, 0.18)
        else:
            return r
        time.sleep(0.5)
    return find(text, exact, maxx)


def click_text(text, exact=False, maxx=0, hold=1.0, fx=0.5):
    r = bring(text, exact, maxx)
    log("click_text", text, r)
    if not r:
        return False
    go(scr(r, fx))
    click()
    time.sleep(hold)
    return True


def nav_icons():
    return js(r"""(function(){var out=[],seen={};var s=document.querySelectorAll('svg');for(var i=0;i<s.length;i++){var r=s[i].getBoundingClientRect();
      if(r.left<75&&r.width>=12&&r.width<=44&&r.top>70){var k=Math.round(r.top/8);if(!seen[k]){seen[k]=1;out.push({x:r.left,y:r.top,w:r.width,h:r.height});}}}
      out.sort(function(a,b){return a.y-b.y});return out;})()""") or []


def nav(route):
    """Click left-rail icons with the real mouse until the page route matches."""
    if route in (view().get("hash") or ""):
        return True
    icons = nav_icons()
    log("nav icons", [(round(i["x"]), round(i["y"])) for i in icons])
    order = list(range(len(icons)))
    if route == "setting":
        order = order[::-1]
    for i in order:
        go(scr(icons[i]))
        click()
        time.sleep(1.3)
        h = view().get("hash") or ""
        log("nav click", i, "->", h)
        if route in h:
            return True
    return False


def dump(tag):
    t = js("document.body.innerText.slice(0,2500)")
    log("DUMP", tag, view(), json.dumps(t, ensure_ascii=False))


def rows():
    return js(r"""(function(){var out=[];var a=document.querySelectorAll('div,span,td');for(var i=0;i<a.length;i++){var el=a[i];if(el.children.length)continue;
      var s=(el.innerText||'').trim();if(/^\d\d:\d\d$/.test(s)){var r=el.getBoundingClientRect();if(r.top>90&&r.top<innerHeight-90&&r.left>innerWidth*0.5)out.push({x:r.left,y:r.top,w:r.width,h:r.height});}}
      out.sort(function(a,b){return a.y-b.y});return out;})()""") or []


BTN = r"""(function(){var re=/^(OK|\u597d\u5427|\u6211\u77e5\u9053\u4e86|\u786e\u5b9a|\u597d\u7684)(\s*[\(\uff08].*)?$/;
  var all=document.querySelectorAll('button');
  for (var i=0;i<all.length;i++){ var el=all[i]; var s=(el.innerText||'').trim(); if(!re.test(s)) continue;
    var r=el.getBoundingClientRect(); if (r.width<4||r.height<4) continue;
    return {x:r.left,y:r.top,w:r.width,h:r.height,text:s.slice(0,40),tag:el.tagName,dis:!!el.disabled}; }
  return null; })()"""


CLOSE = r"""(function(){var hs=document.querySelectorAll('header');
  for (var i=0;i<hs.length;i++){ var h=hs[i]; var p=h.parentElement; if(!p) continue; var t=(p.innerText||'');
    if(!/\u66f4\u65b0\u65e5\u5fd7|\u7248\u672c\u53d8\u5316|Change ?log|Version/i.test(t)) continue;
    var b=h.querySelector('button'); if(!b) continue; var r=b.getBoundingClientRect(); if(r.width<4||r.height<4) continue;
    var pr=p.getBoundingClientRect(); if(pr.width<40||pr.height<40) continue;
    return {x:r.left,y:r.top,w:r.width,h:r.height,text:'close:'+t.trim().slice(0,12),tag:'BUTTON',dis:false}; }
  return null; })()"""


def dismiss_notice(rounds=6):
    """Close the app's own start-up notices (no audio device, the free-software notice, the what's-new window) if showing."""
    done = False
    idle = 0
    for _ in range(rounds):
        r = js(BTN) or js(CLOSE)
        log("notice button", r)
        if not r:
            idle += 1
            if idle >= 2:
                break
            time.sleep(1.2)
            continue
        idle = 0
        go(scr(r), 0.3)
        click()
        time.sleep(1.6)
        done = True
    return done


# ---------- scenes ----------
def s01_agreement():
    """'first launch shows the licence for 20 seconds': read down the agreement, wait for the countdown, press accept."""
    dump("agreement")
    go(WP(0.5, 0.45))
    pause(1.5)
    wheel(-3, 0.7)
    pause(1.5)
    wheel(-3, 0.7)
    pause(1.0)
    r = find("\u63a5\u53d7|Accept")
    log("accept button", r)
    if r:
        go(scr(r))
    t = time.time()
    while time.time() - t < 40:
        r = find("\u63a5\u53d7|Accept")
        if r and not r["dis"] and not re.search(r"\d", r["text"]):
            break
        time.sleep(0.5)
    log("countdown finished after", round(time.time() - t, 1), r)
    shot("s01_ready")
    pause(1.5)
    if r:
        go(scr(r))
        click()
    pause(2.2)
    dismiss_notice()
    pause(1.5)
    dismiss_notice()
    go(WP(0.55, 0.5))
    pause(2.0)
    shot("s01_entered")
    dump("entered")


def s02_home():
    """Hook / transition lines: the playlist square, slow look around and scroll."""
    ok = nav("songList")
    log("songList page", ok)
    pause(2.5)
    go(WP(0.55, 0.45))
    pause(1.5)
    wheel(-4, 0.6)
    pause(2.0)
    wheel(-4, 0.6)
    pause(2.0)
    wheel(8, 0.25)
    pause(1.5)
    shot("s02_home")


def s03_search_fail():
    """'search a song and play it - it cannot play yet': type, Enter, double-click the first result, wait for the notice."""
    nav("search")
    inp = js("(function(){var es=document.querySelectorAll('input'),b=null;for(var i=0;i<es.length;i++){var r=es[i].getBoundingClientRect();if(r.width>80&&r.height>8&&r.top<120&&(!b||r.width>b.w))b={x:r.left,y:r.top,w:r.width,h:r.height};}return b;})()")
    log("search input", inp)
    if inp:
        go(scr(inp, 0.3))
        click()
    pause(0.8)
    type_text(QUERY, 0.3)
    pause(0.8)
    key(VK_RETURN)
    t = time.time()
    rs = []
    while time.time() - t < 25:
        time.sleep(1.0)
        rs = rows()
        if len(rs) >= 3:
            break
    log("result rows", len(rs), "after", round(time.time() - t, 1), view())
    pause(2.0)
    shot("s03_results")
    dump("results")
    if len(rs) >= 2:
        pt = scr(rs[1])
        go((pt[0] - int(WIN["w"] * 0.45), pt[1]), 0.7)
        dclick()
        log("double-clicked row 2")
    for k in range(4):
        pause(2.5)
        shot(f"s03_play_{k}")
    dump("after play")
    pause(1.0)


def s04_pages():
    """'the library is huge - over a thousand pages': wheel to the bottom of the results, page numbers."""
    go(WP(0.55, 0.5))
    wheel(-45, 0.06)
    pause(2.0)
    shot("s04_bottom")
    t = js("document.body.innerText.slice(-400)")
    log("TAIL", json.dumps(t, ensure_ascii=False))
    go(WP(0.6, 0.86))
    pause(2.5)
    wheel(45, 0.04)
    pause(1.5)


def s05_source():
    """'open settings - sources are imported here': settings, the custom source manager dialog."""
    ok = nav("setting")
    log("setting page", ok)
    pause(2.0)
    dump("setting")
    shot("s05_setting")
    ok = click_text("\u81ea\u5b9a\u4e49\u6e90\u7ba1\u7406|Custom Source", hold=2.0)
    shot("s05_dialog")
    dump("source dialog")
    r = find("\u5728\u7ebf\u5bfc\u5165")
    if r:
        go(scr(r))
        pause(2.0)
    r = find("\u672c\u5730\u5bfc\u5165")
    if r:
        go(scr(r))
        pause(2.0)
    key(VK_ESC)
    pause(1.2)
    if find("\u5728\u7ebf\u5bfc\u5165"):
        go(WP(0.5, 0.06))
        click()
        pause(1.0)
        log("dialog still open after Esc; clicked outside ->", bool(find("\u5728\u7ebf\u5bfc\u5165")))
    shot("s05_closed")


def s06_download_settings():
    """'turn on downloads and set the save path': download settings, tick the switch, point at the path."""
    click_text("\u4e0b\u8f7d\u8bbe\u7f6e", exact=True, maxx=330, hold=1.8)
    shot("s06_section")
    r = bring("\u542f\u7528\u4e0b\u8f7d\u529f\u80fd")
    log("enable download", r)
    if r:
        go(scr(r, 0.12), 0.8)
        click()
        pause(2.0)
    shot("s06_enabled")
    r = bring("\u4e0b\u8f7d\u8def\u5f84") or find("\u66f4\u6539")
    if r:
        go(scr(r))
        pause(1.5)
    r = find("\u66f4\u6539", exact=True)
    if r:
        go(scr(r))
        pause(2.0)
    dump("download settings")
    shot("s06_path")


def s07_quality():
    """'several sound qualities to choose from': right-click a result, download, the quality chooser."""
    nav("search")
    pause(1.5)
    rs = rows()
    log("rows for menu", len(rs))
    if len(rs) >= 3:
        pt = scr(rs[2])
        go((pt[0] - int(WIN["w"] * 0.45), pt[1]), 0.7)
        rclick()
        pause(1.5)
        shot("s07_menu")
        dump("menu")
        ok = click_text("\u4e0b\u8f7d", exact=True, hold=2.0)
        shot("s07_quality")
        dump("quality")
        pause(3.0)
        key(VK_ESC)
        pause(1.0)
        go(WP(0.5, 0.05))
        pause(0.5)
        shot("s07_closed")


def s08_theme():
    """Closing lines: settings, switch a couple of colour themes, then back to the playlist square."""
    nav("setting")
    pause(1.5)
    click_text("\u57fa\u672c\u8bbe\u7f6e", exact=True, maxx=330, hold=1.5)
    for name in ("\u84dd\u7530\u751f\u7389", "\u6a59\u9ec4\u6a58\u7eff", "\u7c89\u88c5\u7389\u7422", "\u7eff\u610f\u76ce\u7136"):
        r = bring(name)
        log("theme", name, r)
        if r:
            pt = scr(r)
            go((pt[0], pt[1] - 34), 0.6)
            click()
            pause(2.2)
    shot("s08_theme")
    nav("songList")
    pause(2.0)
    go(WP(0.55, 0.5))
    wheel(-5, 0.6)
    pause(2.5)
    shot("s08_end")


def s09_leaderboard():
    """Extra page browse for transition lines: the charts page."""
    nav("leaderboard")
    pause(2.5)
    go(WP(0.6, 0.45))
    wheel(-5, 0.6)
    pause(2.5)
    shot("s09_board")


def start_env():
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        for cls in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            h = u.FindWindowW(cls, None)
            if h:
                u.ShowWindow(h, 0)
    except Exception:
        traceback.print_exc()
    u.SetCursorPos(SW // 2 + 600, SH // 2 + 380)
    backdrop = subprocess.Popen([sys.executable, os.path.join(here, "backdrop.py")],
                                stdout=open(os.path.join(OUT, "backdrop.log"), "a"), stderr=subprocess.STDOUT)
    time.sleep(2.0)
    log("exe exists:", os.path.exists(APP_EXE), os.path.getsize(APP_EXE) if os.path.exists(APP_EXE) else 0)
    app = subprocess.Popen([APP_EXE, f"--remote-debugging-port={PORT}", "--remote-allow-origins=*", "--disable-gpu", "--lang=zh-CN"], cwd=os.path.dirname(APP_EXE),
                           stdout=open(os.path.join(OUT, "app_stdout.log"), "a"), stderr=subprocess.STDOUT)
    t_app = time.time()
    w = None
    while time.time() - t_app < 60:
        time.sleep(0.5)
        w = refresh_win()
        if w:
            break
    log("app pids:", APP_PIDS(), "window:", w, "after", round(time.time() - t_app, 1))
    if not w:
        shot("no_window")
        log("all windows:", [(x["title"], x["cls"], x["rect"]) for x in windows() if x["title"]])
        return app, backdrop, False
    ww, wh = w["rect"][2] - w["rect"][0], w["rect"][3] - w["rect"][1]
    u.SetWindowPos(w["h"], 0, max(0, (SW - ww) // 2), max(0, (SH - wh) // 2), 0, 0, 0x0001 | 0x0004)
    time.sleep(0.6)
    u.SetForegroundWindow(w["h"])
    w = refresh_win()
    log("window rect:", w["rect"], "client origin/size:", (WIN["x"], WIN["y"], WIN["w"], WIN["h_"]), "cls:", w["cls"], "title:", w["title"])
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
    # the licence countdown starts with the app: record straight away, connect the helper inside the scene
    log("helper connected:", cdp_connect(), view())
    for _ in range(10):
        if dismiss_notice(1):
            break
        time.sleep(0.5)
    go(WP(0.5, 0.45), 0.2)
    R.start("s01_agreement")
    try:
        shot("ready")
        s01_agreement()
        pause(1.5)
    except Exception:
        traceback.print_exc()
    finally:
        R.stop()
    try:
        b = (WIN["x"], WIN["y"], WIN["x"] + WIN["w"], WIN["y"] + WIN["h_"])
        grab(b).save(os.path.join(SHOTS, "00_window_only.png"))
    except Exception:
        traceback.print_exc()
    try:
        if find("Aggregated|Playlist", exact=True):
            log("UI is English; switching language in the app settings")
            nav("setting")
            time.sleep(1.5)
            dump("setting-en")
            ok = click_text("\u7b80\u4f53\u4e2d\u6587", exact=True, hold=2.0)
            log("language switched:", ok, bool(find("\u57fa\u672c\u8bbe\u7f6e")))
            shot("lang")
    except Exception:
        traceback.print_exc()
    plan = [("s02_home", s02_home, 40), ("s03_search_fail", s03_search_fail, 70), ("s04_pages", s04_pages, 35),
            ("s05_source", s05_source, 45), ("s06_download_settings", s06_download_settings, 40), ("s07_quality", s07_quality, 40),
            ("s08_theme", s08_theme, 45), ("s09_leaderboard", s09_leaderboard, 30)]
    for name, fn, need in plan:
        if not APP_PIDS():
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
        try:
            subprocess.run(["taskkill", "/F", "/IM", "lx-music-desktop.exe"], capture_output=True, timeout=20)
        except Exception:
            pass
        for p in HOLD:
            try:
                if p and p.poll() is None:
                    p.terminate()
            except Exception:
                pass
        log("done")
