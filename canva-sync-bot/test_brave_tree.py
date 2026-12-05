import uiautomation as auto
import sys
sys.stdout.reconfigure(encoding='utf-8')

print("Searching for Brave Window...")
brave_win = auto.WindowControl(searchDepth=2, ClassName="Chrome_WidgetWin_1")

if not brave_win.Exists(maxSearchSeconds=3):
    print("Direct ClassName search failed, enumerating all top-level windows:")
    for w in auto.GetRootControl().GetChildren():
        name = w.Name
        cls = w.ClassName
        if any(k in name.lower() for k in ['brave', 'canva', 'people']) or cls == "Chrome_WidgetWin_1":
            print(f"Candidate: '{name}' | Class: '{cls}' | HWND: {w.NativeWindowHandle}")
            brave_win = w
            break

if brave_win.Exists(maxSearchSeconds=1):
    print(f"Found Brave Window: '{brave_win.Name}', HWND: {brave_win.NativeWindowHandle}")
    print("Searching for buttons in Brave window...")
    buttons = brave_win.GetChildren()
    print(f"Top-level children in Brave: {len(buttons)}")
    
    # Search for any button or control with 'undang' or 'salin' or 'anggota'
    all_btns = auto.FindAll(brave_win, lambda c, d: c.ControlType in (auto.ControlType.ButtonControl, auto.ControlType.HyperlinkControl, auto.ControlType.TextControl) and any(w in c.Name.lower() for w in ['undang', 'anggota', 'salin', 'invite', 'copy', 'people']))
    print(f"Found {len(all_btns)} relevant controls:")
    for b in all_btns[:15]:
        print(f" - [{b.ControlTypeName}] Name: '{b.Name}' | Rect: {b.BoundingRectangle}")
else:
    print("No Brave Window detected.")

