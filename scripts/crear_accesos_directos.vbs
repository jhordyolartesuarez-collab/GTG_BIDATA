' Crea los dos accesos directos de GTG.BIDATA en el Escritorio.
' Se ejecuta UNA sola vez con: cscript //nologo scripts\crear_accesos_directos.vbs
' No usa PowerShell (convencion del proyecto). No toca ningun Excel.
Option Explicit

Dim shell, fso, escritorio, raiz, lnk
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

escritorio = shell.SpecialFolders("Desktop")
raiz = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))

' --- Arrancar ---
Set lnk = shell.CreateShortcut(escritorio & "\GTG.BIDATA.lnk")
lnk.TargetPath = raiz & "\ARRANCAR_GTG.cmd"
lnk.WorkingDirectory = raiz
lnk.Description = "Arranca GTG.BIDATA en modo local y remoto, y abre la interfaz"
lnk.IconLocation = "shell32.dll,13"
lnk.WindowStyle = 1
lnk.Save
WScript.Echo "OK: " & escritorio & "\GTG.BIDATA.lnk"

' --- Detener ---
Set lnk = shell.CreateShortcut(escritorio & "\GTG.BIDATA - Detener.lnk")
lnk.TargetPath = raiz & "\DETENER_GTG.cmd"
lnk.WorkingDirectory = raiz
lnk.Description = "Cierra el acceso remoto y detiene GTG.BIDATA"
lnk.IconLocation = "shell32.dll,27"
lnk.WindowStyle = 1
lnk.Save
WScript.Echo "OK: " & escritorio & "\GTG.BIDATA - Detener.lnk"
