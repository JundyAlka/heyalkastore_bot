import os
import sys
import time
import json
import subprocess
import ctypes
from PIL import ImageGrab
import win32gui
import win32con
import win32clipboard
import requests
from requests.auth import HTTPBasicAuth

sys.stdout.reconfigure(encoding='utf-8')

print("=== TESTING AUTONOMOUS CANVA REFRESH PIPELINE ===")

# Step 0: Ensure desktop access
user32 = ctypes.windll.user32
hwinsta = user32.OpenWindowStationW('WinSta0', False, 0x037F)
if hwinsta:
    user32.SetProcessWindowStation(hwinsta)
hdesk = user32.OpenDesktopW('Default', 0, False, 0x01FF)
if hdesk:
    user32.SetThreadDesktop(hdesk)

# Step 1: Find Brave window
hwnd = 0
for w_hwnd in [66478]:
    if win32gui.IsWindow(w_hwnd) and win32gui.IsWindowVisible(w_hwnd):
        hwnd = w_hwnd
        break

if not hwnd:
    def enum_cb(h, _):
        global hwnd
        if win32gui.IsWindowVisible(h):
            cls = win32gui.GetClassName(h)
            if cls == "Chrome_WidgetWin_1":
                title = win32gui.GetWindowText(h).lower()
                if "brave" in title or "canva" in title:
                    hwnd = h
                    return False
        return True
    win32gui.EnumWindows(enum_cb, 0)

print(f"Brave HWND: {hwnd}")
if not hwnd:
    print("Brave window not found!")
    sys.exit(1)

# Step 2: Switch to Canva tab using UIAutomation if not already active
import uiautomation as auto
brave_ctrl = auto.ControlFromHandle(hwnd)
print(f"Brave window title: {brave_ctrl.Name}")

def find_canva_tab(c):
    if c.ControlType == auto.ControlType.TabItemControl and 'canva' in c.Name.lower():
        return c
    for child in c.GetChildren():
        res = find_canva_tab(child)
        if res:
            return res
    return None

canva_tab = find_canva_tab(brave_ctrl)
if canva_tab:
    print(f"Found Canva tab: '{canva_tab.Name}', activating...")
    canva_tab.Click(simulateMove=False)
    time.sleep(1.0)
else:
    print("Canva tab not found in open tabs, opening URL in Brave...")
    subprocess.Popen([r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe", "https://www.canva.com/settings/people"])
    time.sleep(3.5)

# Bring Brave to front
win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
user32.SetForegroundWindow(hwnd)
time.sleep(0.5)

# Step 3: Clear clipboard
win32clipboard.OpenClipboard()
win32clipboard.EmptyClipboard()
win32clipboard.CloseClipboard()

rect = win32gui.GetWindowRect(hwnd)
win_x, win_y, win_right, win_bottom = rect
width = win_right - win_x
height = win_bottom - win_y
print(f"Brave Window Rect: ({win_x}, {win_y}) to ({win_right}, {win_bottom}) [{width}x{height}]")

# Step 4: Capture Screenshot of Brave & Run OCR to find Invite Button
temp_page = r"D:\project\hermes agent\canva-sync-bot\temp_page.png"
im_page = ImageGrab.grab(bbox=rect, all_screens=True)
im_page.save(temp_page)

ocr_script = r"D:\project\hermes agent\canva-sync-bot\win_ocr.ps1"
res_ocr = subprocess.run([
    'powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass',
    '-File', ocr_script, '-ImagePath', temp_page
], capture_output=True, text=True)

try:
    ocr_lines = json.loads(res_ocr.stdout)
except Exception:
    ocr_lines = []

print(f"OCR Page Lines: {len(ocr_lines)}")
invite_target = None
for item in ocr_lines:
    txt = item.get("Text", "").lower()
    if any(k in txt for k in ["tinjau dan undang", "undang anggota", "undang ke tim", "undang orang"]):
        invite_target = item
        break

if not invite_target:
    # secondary check
    for item in ocr_lines:
        txt = item.get("Text", "").lower()
        if "undang" in txt and not any(k in txt for k in ["sekolah", "sepertinya"]):
            invite_target = item
            break

if invite_target:
    click_inv_x = win_x + invite_target["X"] + invite_target["W"] // 2
    click_inv_y = win_y + invite_target["Y"] + invite_target["H"] // 2
    print(f"Target Invite Button Found: '{invite_target['Text']}' at screen ({click_inv_x}, {click_inv_y})")
else:
    click_inv_x = int(win_x + width * 0.74)
    click_inv_y = int(win_y + height * 0.22)
    print(f"Invite Button not found via OCR, using fallback coordinates ({click_inv_x}, {click_inv_y})")

# Click Invite Button
user32.SetCursorPos(click_inv_x, click_inv_y)
time.sleep(0.1)
user32.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
time.sleep(0.08)
user32.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
print("Clicked Invite Button, waiting 1.6s for modal dialog...")
time.sleep(1.6)

# Step 5: Capture Modal & Run OCR to find Copy Button
temp_modal = r"D:\project\hermes agent\canva-sync-bot\temp_modal.png"
im_modal = ImageGrab.grab(bbox=rect, all_screens=True)
im_modal.save(temp_modal)

res_modal_ocr = subprocess.run([
    'powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass',
    '-File', ocr_script, '-ImagePath', temp_modal
], capture_output=True, text=True)

try:
    modal_lines = json.loads(res_modal_ocr.stdout)
except Exception:
    modal_lines = []

print(f"OCR Modal Lines: {len(modal_lines)}")
copy_target = None
for item in modal_lines:
    txt = item.get("Text", "").lower()
    if any(k in txt for k in ["salin tautan", "salin tautan undangan", "salin", "copy link", "sudah disalin"]):
        copy_target = item
        break

if copy_target:
    click_copy_x = win_x + copy_target["X"] + copy_target["W"] // 2
    click_copy_y = win_y + copy_target["Y"] + copy_target["H"] // 2
    print(f"Target Copy Button Found: '{copy_target['Text']}' at screen ({click_copy_x}, {click_copy_y})")
else:
    click_copy_x = int(win_x + width * 0.408)
    click_copy_y = int(win_y + height * 0.485)
    print(f"Copy Button not found via OCR, using fallback coordinates ({click_copy_x}, {click_copy_y})")

# Click Copy Button
user32.SetCursorPos(click_copy_x, click_copy_y)
time.sleep(0.1)
user32.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
time.sleep(0.08)
user32.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
print("Clicked Copy Button!")
time.sleep(0.6)

# Press Escape to close modal cleanly
user32.keybd_event(0x1B, 0, 0, 0)
time.sleep(0.05)
user32.keybd_event(0x1B, 0, win32con.KEYEVENTF_KEYUP, 0)
print("Closed modal with Escape key.")

# Step 6: Verify Clipboard Content
time.sleep(0.5)
win32clipboard.OpenClipboard()
clip_text = ""
if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
    clip_text = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
win32clipboard.CloseClipboard()

print(f"Clipboard Text: {clip_text}")

import re
m = re.search(r'https?://[^\s]*canva\.com/[^\s]*token=[a-zA-Z0-9_\-]+[^\s]*', clip_text)
if m:
    canva_link = m.group(0)
    print(f"SUCCESS! Extracted Canva link: {canva_link}")
else:
    print("FAILED to extract Canva link from clipboard!")

