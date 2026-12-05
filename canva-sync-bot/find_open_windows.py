import ctypes
from ctypes import wintypes
import sys
sys.stdout.reconfigure(encoding='utf-8')

user32 = ctypes.windll.user32
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

titles = []
def proc(hwnd, lparam):
    if user32.IsWindowVisible(hwnd):
        length = user32.GetWindowTextLengthW(hwnd)
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            titles.append((hwnd, buf.value))
    return True

user32.EnumWindows(WNDENUMPROC(proc), 0)

print(f"Total windows: {len(titles)}")
for h, t in titles:
    print(f"HWND: {h} (0x{h:08X}) | Title: {t}")
