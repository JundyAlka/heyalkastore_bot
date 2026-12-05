' Heyalk Store - Canva Autonomous Startup & GUI Launcher (No CLI/Terminal)
' Checks VPS link -> opens Brave & grabs new link via Vision OCR if expired -> closes tab & app automatically.

Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

ScriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
PythonW = "C:\Users\Acer\AppData\Local\hermes\hermes-agent\venv\Scripts\pythonw.exe"
ScriptPy = ScriptDir & "\canva_sync_bot.py"

WshShell.CurrentDirectory = ScriptDir
Cmd = """" & PythonW & """ """ & ScriptPy & """ --gui-auto"
WshShell.Run Cmd, 1, False
