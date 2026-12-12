' Roda start_silent.bat sem mostrar janela. Chamado pela tarefa agendada "AgentsDashboard".
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
CreateObject("WScript.Shell").Run Chr(34) & here & "\start_silent.bat" & Chr(34), 0, False
