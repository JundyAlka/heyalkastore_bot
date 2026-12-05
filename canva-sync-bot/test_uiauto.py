import sys
import time
import ctypes
import uiautomation as auto

sys.stdout.reconfigure(encoding='utf-8')
user32 = ctypes.windll.user32
hwinsta = user32.OpenWindowStationW('WinSta0', False, 0x037F)
if hwinsta:
    user32.SetProcessWindowStation(hwinsta)
hdesk = user32.OpenDesktopW('Default', 0, False, 0x01FF)
if hdesk:
    user32.SetThreadDesktop(hdesk)

brave = auto.ControlFromHandle(66478)
doc = None
def find_doc(c):
    if c.ControlType == auto.ControlType.DocumentControl:
        return c
    for child in c.GetChildren():
        res = find_doc(child)
        if res:
            return res
    return None

doc = find_doc(brave)
p0 = doc.GetChildren()[0]
print(f"p0 children count: {len(p0.GetChildren())}")
for i, c in enumerate(p0.GetChildren()):
    print(f"p0 child {i}: [{c.ControlTypeName}] Name: '{c.Name}' | Rect: {c.BoundingRectangle}")
