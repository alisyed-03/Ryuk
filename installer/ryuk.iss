; Inno Setup 6.3+ script for Ryuk (Windows installer, x64 or ARM64).
; Normally run by `python scripts/build.py`, which passes:
;   iscc /DAppVersion=1.0.0 /DAppArch=x64|arm64 /DOutputName=Ryuk-1.0.0-windows-x64-setup installer\ryuk.iss
; Installs per-user (no administrator rights needed).

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef AppArch
  #define AppArch "x64"
#endif
#ifndef OutputName
  #define OutputName "Ryuk-" + AppVersion + "-windows-" + AppArch + "-setup"
#endif

#if AppArch == "arm64"
  ; Native ARM64 build: only installs on ARM64 Windows.
  #define ArchAllowed "arm64"
#else
  ; x64 build: also installs on Windows 11 on ARM, which runs it under emulation.
  #define ArchAllowed "x64compatible"
#endif

[Setup]
AppId={{6F1E7A52-4C1B-4C77-9D4B-8E7B2C1A9F30}
AppName=Ryuk
AppVersion={#AppVersion}
AppVerName=Ryuk {#AppVersion} ({#AppArch})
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
OutputBaseFilename={#OutputName}
SetupIconFile=..\src\ryuk\assets\ryuk.ico
UninstallDisplayIcon={app}\Ryuk.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed={#ArchAllowed}
ArchitecturesInstallIn64BitMode={#ArchAllowed}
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
