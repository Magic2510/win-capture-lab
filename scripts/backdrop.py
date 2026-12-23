"""Plain full-screen backdrop behind the app, so recordings show only the app on a clean background."""
import ctypes
import tkinter as tk

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass
from PIL import Image, ImageTk

root = tk.Tk()
root.overrideredirect(True)
u = ctypes.windll.user32
W, H = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
root.geometry(f"{W}x{H}+0+0")
top, bot = (22, 28, 44), (9, 11, 20)
col = Image.new("RGB", (1, H))
for y in range(H):
    t = y / max(1, H - 1)
    col.putpixel((0, y), tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
img = ImageTk.PhotoImage(col.resize((W, H)))
lab = tk.Label(root, image=img, bd=0, highlightthickness=0, cursor="arrow")
lab.pack()
root.update()
hwnd = u.GetParent(root.winfo_id()) or root.winfo_id()
GWL_EXSTYLE = -20
st = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
u.SetWindowLongW(hwnd, GWL_EXSTYLE, st | 0x08000000 | 0x00000080)  # NOACTIVATE | TOOLWINDOW
root.mainloop()
