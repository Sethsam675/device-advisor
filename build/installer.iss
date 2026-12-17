; ============================================================
;  Inno Setup script - builds DeviceAdvisorSetup.exe
;  1. Build the exe first:  build\build-windows.bat
;  2. Install Inno Setup:   https://jrsoftware.org/isinfo.php
;  3. Open this file in Inno Setup and click Compile (or run ISCC.exe installer.iss)
;  Output: build\Output\DeviceAdvisorSetup.exe
; ============================================================

#define MyAppName "Device Advisor"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Tech Revive Developers"
#define MyAppExeName "DeviceAdvisor.exe"

[Setup]
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\Device Advisor
DefaultGroupName=Device Advisor
DisableProgramGroupPage=yes
OutputDir=Output
OutputBaseFilename=DeviceAdvisorSetup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=icon.ico
; Use a non-admin install location if you prefer per-user:
; PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; The built exe (one folder up, in dist\)
Source: "..\dist\DeviceAdvisor.exe"; DestDir: "{app}"; Flags: ignoreversion
; Optional: ship adb/fastboot so technicians need nothing else installed.
; Put adb.exe, fastboot.exe and their DLLs in  build\platform-tools\  before compiling.
Source: "platform-tools\*"; DestDir: "{app}\platform-tools"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist

[Icons]
Name: "{group}\Device Advisor"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall Device Advisor"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Device Advisor"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch Device Advisor now"; Flags: nowait postinstall skipifsilent
