; Inno Setup script for Ryuk (Windows installer).
; Build:  iscc /DAppVersion=0.1.0 installer\ryuk.iss   (after python scripts\build.py)
; Installs per-user (no administrator rights needed).

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6F1E7A52-4C1B-4C77-9D4B-8E7B2C1A9F30}
AppName=Ryuk
AppVersion={#AppVersion}
AppVerName=Ryuk {#AppVersion}
AppPublisher=Ryuk contributors
AppPublisherURL=https://github.com/alisyed-03/Ryuk
AppSupportURL=https://github.com/alisyed-03/Ryuk/issues
DefaultDirName={localappdata}\Programs\Ryuk
DefaultGroupName=Ryuk
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=Ryuk-Setup-{#AppVersion}
SetupIconFile=..\src\ryuk\assets\ryuk.ico
UninstallDisplayIcon={app}\Ryuk.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\Ryuk\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Ryuk"; Filename: "{app}\Ryuk.exe"
Name: "{autodesktop}\Ryuk"; Filename: "{app}\Ryuk.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Ryuk.exe"; Description: "{cm:LaunchProgram,Ryuk}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Settings, history and downloaded tools live in %LOCALAPPDATA%\Ryuk and are kept,
; so reinstalling preserves them. Downloaded media is never touched.
Type: filesandordirs; Name: "{app}"
