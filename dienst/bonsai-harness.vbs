' Runs bonsai-harness.ps1 without an extra console window; the script opens its own terminal window.
' Double-click: Claude Code with the local model. Arguments (for example -Chat) are passed on.
Option Explicit
Dim fso, shell, script, extra, i
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
script = fso.BuildPath(fso.GetParentFolderName(WScript.ScriptFullName), "bonsai-harness.ps1")
extra = ""
For i = 0 To WScript.Arguments.Count - 1
    extra = extra & " """ & WScript.Arguments(i) & """"
Next
shell.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & script & """" & extra, 0, False
