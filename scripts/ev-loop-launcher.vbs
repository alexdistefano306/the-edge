' ev-loop-launcher.vbs - launches the EV publish loop hidden, at login.
' Place (a copy of) this in the user's Startup folder:
'   %APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup
' Window style 0 = fully hidden (no console flash); False = don't wait.
' Running from Startup means the loop lives in the interactive session (Session 1),
' which is required for Camoufox/Firefox to launch. See scripts\ev-loop.ps1.
CreateObject("WScript.Shell").Run _
  "powershell.exe -NoProfile -ExecutionPolicy Bypass -File ""C:\Users\Alex\Documents\Claude\Projects\The Edge Prediction Model\scripts\ev-loop.ps1""", _
  0, False
