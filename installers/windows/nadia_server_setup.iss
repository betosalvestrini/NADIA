; Inno Setup 6 script producing NadiaServer-2.0.0-windows.exe (Headless --serve-only Server)
; Build on Windows with: ISCC.exe installers\windows\nadia_server_setup.iss

#define MyAppName "N.A.D.I.A. Server"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "N.A.D.I.A. Contributors"
#define MyAppURL "https://github.com/betosalvestrini/NADIA"

[Setup]
AppId={{7A93B210-6C8F-4E91-9A25-44E8F8D1A151}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={localappdata}\NADIA-Server
DefaultGroupName={#MyAppName}
LicenseFile=..\..\LICENSE
OutputDir=..\..\dist\installers
OutputBaseFilename=NadiaServer-{#MyAppVersion}-windows
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Files]
Source: "install-windows.ps1"; DestDir: "{app}\installers"; Flags: ignoreversion
Source: "..\..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installers\install-windows.ps1"" -InstallDir ""{app}"" -RescueServeOnly"; StatusMsg: "Setting up N.A.D.I.A. Server (--serve-only)..."; Flags: runhidden waituntilterminated

[Icons]
Name: "{group}\N.A.D.I.A. Server (Serve-Only)"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\start-nadia.ps1"""
Name: "{group}\Uninstall N.A.D.I.A. Server"; Filename: "{uninstallexe}"
