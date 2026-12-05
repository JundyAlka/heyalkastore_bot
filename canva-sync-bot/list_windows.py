import ctypes, win32gui
user32 = ctypes.windll.user32
hwinsta = user32.OpenWindowStationW('WinSta0', False, 0x037F)
if hwinsta: user32.SetProcessWindowStation(hwinsta)
hdesk = user32.OpenDesktopW('Default', 0, False, 0x01FF)
if hdesk: user32.SetThreadDesktop(hdesk)

def cb(h, _):
    if win32gui.IsWindowVisible(h) and win32gui.GetClassName(h) == 'Chrome_WidgetWin_1':
        print(f'{h}: "{win32gui.GetWindowText(h)}"')
    return True

win32gui.EnumWindows(cb, 0)

