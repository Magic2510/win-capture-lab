"""Start the app's own, unmodified source file. Adds a read-only helper that, on request,
writes the on-screen positions of the visible controls to a file (nothing in the app is changed)."""
import json
import os
import sys
import tkinter as tk

SRC = os.path.abspath(sys.argv[1])
DUMP = os.environ.get("UI_DUMP", "ui_dump.json")
REQ = DUMP + ".req"
STATE_KEYS = ["swarm_paused", "show_fake_cursors", "MOVEMENT_EFFECTS_ENABLED", "MOVEMENT_MOTION_TRAIL_ENABLED",
              "MOVEMENT_SPEED_GLOW_ENABLED", "MOVEMENT_MOTION_STREAK_ENABLED", "MOVEMENT_SPARK_PARTICLES_ENABLED",
              "MOVEMENT_RIPPLE_BURST_ENABLED", "MOVEMENT_COMET_TAIL_ENABLED", "MOVEMENT_SPEED_LINES_ENABLED",
              "MOVEMENT_MAGNETIC_ORBIT_ENABLED", "CLICK_EFFECTS_ENABLED", "CLICK_EFFECT_LEFT_ENABLED",
              "CLICK_EFFECT_STYLE", "IDLE_EFFECT_ENABLED", "IDLE_EFFECT_STYLE", "IDLE_EFFECT_NEON_ENABLED",
              "CURSOR_TINT_ENABLED", "CURSOR_TINT_STYLE", "CURSOR_TINT_MULTI_PRESET", "CURSOR_TINT_BRIGHT_NEON",
              "CURRENT_PRESET_NAME", "control_panel_visible", "transparent_active", "native_dialog_open",
              "PERFORMANCE_TARGET_FPS"]
NS = {"__name__": "__main__", "__file__": SRC, "__builtins__": __builtins__}
VALUE_CLASSES = ("CTkCheckBox", "CTkSwitch", "CTkComboBox", "CTkEntry", "CTkOptionMenu", "CTkSlider")


def _isect(a, b):
    return [max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])]


def _walk(w, clip, vview, hview, hsb, top, out):
    try:
        if not int(w.winfo_exists()):
            return
        cls = type(w).__name__
        istop = isinstance(w, (tk.Tk, tk.Toplevel))
        if not w.winfo_viewable():
            return
        x, y, ww, hh = w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()
    except Exception:
        return
    rect = [x, y, x + ww, y + hh]
    if istop:
        clip = list(rect)
        vview = hview = hsb = None
        try:
            top = str(w.title())
        except Exception:
            top = cls
    text = None
    try:
        t = w.cget("text")
        if isinstance(t, str) and t:
            text = t
    except Exception:
        pass
    val = None
    values = None
    try:
        if cls in VALUE_CLASSES:
            val = w.get()
        if cls == "CTkComboBox":
            values = list(w.cget("values"))
    except Exception:
        pass
    try:
        kids = list(tk.Misc.winfo_children(w))
    except Exception:
        kids = []
    if isinstance(w, tk.Canvas):
        if any(hasattr(k, "_parent_canvas") for k in kids):
            vview = _isect(clip, rect)
        else:
            try:
                sibs = [s for s in tk.Misc.winfo_children(w.master) if type(s).__name__ == "Scrollbar"]
            except Exception:
                sibs = []
            if sibs:
                s = sibs[0]
                hview = _isect(clip, rect)
                try:
                    hsb = {"rect": [s.winfo_rootx(), s.winfo_rooty(), s.winfo_rootx() + s.winfo_width(),
                                    s.winfo_rooty() + s.winfo_height()], "get": [float(v) for v in s.get()]}
                except Exception:
                    hsb = None
    if istop or text is not None or val is not None or cls in ("Spinbox",):
        e = {"cls": cls, "text": text, "rect": rect, "clip": clip, "top": top}
        if val is not None:
            e["val"] = val if isinstance(val, (int, float, str, bool)) else str(val)
        if values is not None:
            e["values"] = values
        if vview:
            e["vview"] = vview
        if hview:
            e["hview"] = hview
        if hsb:
            e["hsb"] = hsb
        out.append(e)
    nclip = _isect(clip, rect)
    for k in kids:
        _walk(k, nclip, vview, hview, hsb, top, out)


def _dump(root):
    out = []
    _walk(root, [0, 0, 99999, 99999], None, None, None, "", out)
    state = {}
    for k in STATE_KEYS:
        v = NS.get(k)
        if isinstance(v, (int, float, str, bool)) or v is None:
            state[k] = v
    tmp = DUMP + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"widgets": out, "state": state}, f)
    os.replace(tmp, DUMP)


_orig_mainloop = tk.Tk.mainloop


def _mainloop(self, n=0):
    def poll():
        try:
            if os.path.exists(REQ):
                try:
                    _dump(self)
                finally:
                    os.remove(REQ)
        except Exception as exc:
            try:
                with open(DUMP + ".err", "a", encoding="utf-8") as f:
                    f.write(repr(exc) + "\n")
            except Exception:
                pass
        self.after(80, poll)

    self.after(300, poll)
    return _orig_mainloop(self, n)


tk.Tk.mainloop = _mainloop
sys.argv = [SRC]
sys.path.insert(0, os.path.dirname(SRC))
os.chdir(os.path.dirname(SRC))
with open(SRC, "r", encoding="utf-8") as f:
    code = compile(f.read(), SRC, "exec")
exec(code, NS)
