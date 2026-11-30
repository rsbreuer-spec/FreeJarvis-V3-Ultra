' Runs jarvis-start.ps1 without any console window.
' Double-click (no arguments): start everything and open the Jarvis page in the browser.
' With arguments (autostart shortcut: -Monitor N): pass them on unchanged.
Option Explicit
Dim fso, shell, script, extra, i
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
script = fso.BuildPath(fso.GetParentFolderName(WScript.ScriptFullName), "jarvis-start.ps1")
extra = ""
For i = 0 To WScript.Arguments.Count - 1
    extra = extra & " " & WScript.Arguments(i)
Next
If WScript.Arguments.Count = 0 Then extra = " -Browser"
shell.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & script & """" & extra, 0, False
