Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "D:\Code\LAG-master"
sh.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -File ""D:\Code\LAG-master\scripts\start_gui.ps1""", 0, False
