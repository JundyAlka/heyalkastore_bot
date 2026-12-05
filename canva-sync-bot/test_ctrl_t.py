import ctypes
import time
import subprocess
import json
import re
import win32gui
import win32con
import win32clipboard
from PIL import ImageGrab

user32 = ctypes.windll.user32
hwinsta = user32.OpenWindowStationW('WinSta0', False, 0x037F)
if hwinsta:
    user32.SetProcessWindowStation(hwinsta)
hdesk = user32.OpenDesktopW('Default', 0, False, 0x01FF)
if hdesk:
    user32.SetThreadDesktop(hdesk)

hwnd = 66478
print("Bringing Brave to foreground...")
win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
user32.SetForegroundWindow(hwnd)
time.sleep(0.5)

# Step 1: Open new tab via Ctrl+T
print("Opening new tab (Ctrl+T)...")
user32.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
user32.keybd_event(ord('T'), 0, 0, 0)
time.sleep(0.05)
user32.keybd_event(ord('T'), 0, win32con.KEYEVENTF_KEYUP, 0)
user32.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
time.sleep(0.8)

# Step 2: Put URL into clipboard and paste (Ctrl+V) then Enter
print("Navigating to https://www.canva.com/settings/people...")
win32clipboard.OpenClipboard()
win32clipboard.EmptyClipboard()
win32clipboard.SetClipboardData(win32clipboard.CF_UNICODETEXT, "https://www.canva.com/settings/people")
win32clipboard.CloseClipboard()

user32.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
user32.keybd_event(ord('V'), 0, 0, 0)
time.sleep(0.05)
user32.keybd_event(ord('V'), 0, win32con.KEYEVENTF_KEYUP, 0)
user32.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
time.sleep(0.05)

# Press Enter
user32.keybd_event(win32con.VK_RETURN, 0, 0, 0)
time.sleep(0.05)
user32.keybd_event(win32con.VK_RETURN, 0, win32con.KEYEVENTF_KEYUP, 0)

print("Waiting 4.0s for Canva Settings People page to load...")
time.sleep(4.0)

# Clear clipboard for link detection
win32clipboard.OpenClipboard()
win32clipboard.EmptyClipboard()
win32clipboard.CloseClipboard()

# Step 3: Screenshot and OCR for Invite Button
rect = win32gui.GetWindowRect(hwnd)
win_x, win_y, win_right, win_bottom = rect
im_page = ImageGrab.grab(bbox=rect, all_screens=True)
temp_p = r"D:\project\hermes agent\canva-sync-bot\test_page_ctrl_t.png"
im_page.save(temp_p)

res = subprocess.run([
    'powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass',
    '-File', r'D:\project\hermes agent\canva-sync-bot\win_ocr.ps1',
    '-ImagePath', temp_p
], capture_output=True, text=True)

lines = json.loads(res.stdout) if res.stdout else []
print(f"Page OCR lines: {len(lines)}")

invite_btn = None
for item in lines:
    t = item['Text'].lower()
    if any(k in t for k in ["tinjau dan undang", "undang anggota", "undang ke tim", "undang orang"]):
        invite_btn = item
        break

if not invite_btn:
    for item in lines:
        t = item['Text'].lower()
        if "undang" in t and not any(k in t for k in ["sekolah", "sepertinya"]):
            invite_btn = item
            break

if invite_btn:
    cx = win_x + invite_btn['X'] + invite_btn['W'] // 2
    cy = win_y + invite_btn['Y'] + invite_btn['H'] // 2
    print(f"Found invite button '{invite_btn['Text']}' at screen ({cx}, {cy}). Clicking...")
    user32.SetCursorPos(cx, cy)
    time.sleep(0.1)
    user32.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.08)
    user32.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(1.8)
else:
    print("Invite button not found via OCR!")

# Step 4: Screenshot Modal and OCR for Copy Button
im_modal = ImageGrab.grab(bbox=rect, all_screens=True)
temp_m = r"D:\project\hermes agent\canva-sync-bot\test_modal_ctrl_t.png"
im_modal.save(temp_m)

res_m = subprocess.run([
    'powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass',
    '-File', r'D:\project\hermes agent\canva-sync-bot\win_ocr.ps1',
    '-ImagePath', temp_m
], capture_output=True, text=True)

modal_lines = json.loads(res_m.stdout) if res_m.stdout else []
print(f"Modal OCR lines: {len(modal_lines)}")

copy_btn = None
for item in modal_lines:
    t = item['Text'].lower()
    if any(k in t for k in ["salin tautan", "salin tautan undangan", "salin", "copy link", "sudah disalin"]):
        copy_btn = item
        break

if copy_btn:
    cx = win_x + copy_btn['X'] + copy_btn['W'] // 2
    cy = win_y + copy_btn['Y'] + copy_btn['H'] // 2
    print(f"Found copy button '{copy_btn['Text']}' at screen ({cx}, {cy}). Clicking...")
    user32.SetCursorPos(cx, cy)
    time.sleep(0.15)
    user32.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.1)
    user32.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
else:
    print("Copy button not found via OCR!")

# Step 5: Wait in loop for clipboard to receive Canva link (up to 6.0 seconds)
print("Waiting for clipboard to receive Canva invite link...")
captured_link = ""
start_wait = time.time()
while time.time() - start_wait < 6.0:
    try:
        win32clipboard.OpenClipboard()
        text = ""
        if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
            text = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
        win32clipboard.CloseClipboard()
        if "canva.com" in text and "token=" in text:
            captured_link = text.strip()
            print(f"Successfully detected in clipboard after {time.time() - start_wait:.2f}s!")
            break
    except Exception:
        pass
    time.sleep(0.3)

# If still not captured, try clicking again once
if not captured_link and copy_btn:
    print("Retrying copy click once...")
    user32.SetCursorPos(cx, cy)
    time.sleep(0.1)
    user32.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.1)
    user32.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(1.5)
    try:
        win32clipboard.OpenClipboard()
        if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
            text = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
            if "canva.com" in text and "token=" in text:
                captured_link = text.strip()
        win32clipboard.CloseClipboard()
    except Exception:
        pass

print(f"RESULT LINK: {captured_link}")

# Step 6: Close tab via Ctrl+W cleanly
print("Closing temporary tab (Ctrl+W)...")
user32.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
user32.keybd_event(ord('W'), 0, 0, 0)
time.sleep(0.05)
user32.keybd_event(ord('W'), 0, win32con.KEYEVENTF_KEYUP, 0)
user32.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
print("Done!")
