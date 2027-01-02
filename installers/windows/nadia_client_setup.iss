; Inno Setup 6 script producing NadiaClient-2.0.0-windows.exe (Zero-LLM Thin Client)
; Build on Windows with: ISCC.exe installers\windows\nadia_client_setup.iss

#define MyAppName "N.A.D.I.A. Client"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "N.A.D.I.A. Contributors"
#define MyAppURL "https://github.com/betosalvestrini/NADIA"

[Setup]
AppId={{7A93B210-6C8F-4E91-9A25-44E8F8D1A152}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={localappdata}\NADIA-Client
DefaultGroupName={#MyAppName}
LicenseFile=..\..\LICENSE
OutputDir=..\..\dist\installers
OutputBaseFilename=NadiaClient-{#MyAppVersion}-windows
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"; Flags: checkedonce

[Files]
Source: "start-nadia-client.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\apps\desktop\dist\*"; DestDir: "{app}\web"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\N.A.D.I.A. Client"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\start-nadia-client.ps1"""
Name: "{group}\Uninstall N.A.D.I.A. Client"; Filename: "{uninstallexe}"
Name: "{userdesktop}\N.A.D.I.A. Client"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\start-nadia-client.ps1"""; Tasks: desktopicon
