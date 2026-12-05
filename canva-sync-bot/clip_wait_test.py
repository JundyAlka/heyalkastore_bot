import time
import win32clipboard

def wait_for_canva_clipboard(timeout=5.0):
    start = time.time()
    while time.time() - start < timeout:
        try:
            win32clipboard.OpenClipboard()
            text = ""
            if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                text = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
            win32clipboard.CloseClipboard()
            if "canva.com" in text and "token=" in text:
                return text
        except Exception:
            pass
        time.sleep(0.2)
    return ""

