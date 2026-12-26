Set fso = CreateObject("Scripting.FileSystemObject")
rootDir = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = rootDir
WshShell.Run """" & rootDir & "\.venv\Scripts\pythonw.exe"" """ & rootDir & "\amadeus_assistant.py""", 0, False
