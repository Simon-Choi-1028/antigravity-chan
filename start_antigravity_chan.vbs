Set fso = CreateObject("Scripting.FileSystemObject")
RootDir = fso.GetParentFolderName(WScript.ScriptFullName)
PyExe = RootDir & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(PyExe) Then PyExe = "pythonw.exe"
AppScript = RootDir & "\app\mascot_app.py"
Set WshShell = CreateObject("WScript.Shell")
WshShell.Run """" & PyExe & """ """ & AppScript & """ --greet", 0, False
