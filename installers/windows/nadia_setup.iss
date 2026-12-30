; Inno Setup 6 script producing NadiaSetup.exe (Phase 20B)
; Build on Windows with: ISCC.exe installers\windows\nadia_setup.iss

#define MyAppName "N.A.D.I.A."
#define MyAppVersion "1.9.0"
#define MyAppPublisher "N.A.D.I.A. Contributors"
#define MyAppURL "https://github.com/betosalvestrini/NADIA"

[Setup]
AppId={{7A93B210-6C8F-4E91-9A25-44E8F8D1A150}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={localappdata}\NADIA
DefaultGroupName={#MyAppName}
LicenseFile=..\..\LICENSE
OutputDir=..\..\dist\installers
OutputBaseFilename=NadiaSetup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"; Flags: checkedonce
Name: "rescue"; Description: "Configure as headless Serve-Only appliance (old-hardware rescue)"; GroupDescription: "Deployment mode:"; Flags: unchecked

[Files]
Source: "install-windows.ps1"; DestDir: "{app}\installers"; Flags: ignoreversion
Source: "..\..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installers\install-windows.ps1"" -InstallDir ""{app}"""; StatusMsg: "Setting up N.A.D.I.A. local environment..."; Flags: runhidden waituntilterminated; Tasks: not rescue
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installers\install-windows.ps1"" -InstallDir ""{app}"" -RescueServeOnly"; StatusMsg: "Configuring N.A.D.I.A. Serve-Only rescue appliance..."; Flags: runhidden waituntilterminated; Tasks: rescue

[Icons]
Name: "{group}\N.A.D.I.A."; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\start-nadia.ps1"""
Name: "{group}\Uninstall N.A.D.I.A."; Filename: "{uninstallexe}"
Name: "{userdesktop}\N.A.D.I.A."; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\start-nadia.ps1"""; Tasks: desktopicon
