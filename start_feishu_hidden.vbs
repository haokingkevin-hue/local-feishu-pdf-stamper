Option Explicit

Dim fso, shell, appDir, file, serviceExe
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
appDir = fso.GetParentFolderName(WScript.ScriptFullName)
serviceExe = ""

For Each file In fso.GetFolder(appDir).Files
    If LCase(fso.GetExtensionName(file.Name)) = "exe" Then
        If LCase(file.Name) <> "localstampassistant.exe" Then
            serviceExe = file.Path
        End If
    End If
Next

If serviceExe <> "" Then
    shell.CurrentDirectory = appDir
    shell.Run Chr(34) & serviceExe & Chr(34), 0, False
End If
