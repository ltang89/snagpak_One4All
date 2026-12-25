; One4All Windows 10 / 11 Installer (Inno Setup 6)
#ifndef MyAppVersion
  #define MyAppVersion "4.0.0"
#endif
#ifndef MySourceDir
  #define MySourceDir "..\..\dist\One4All"
#endif
#ifndef MyOutputDir
  #define MyOutputDir "..\..\release-files-windows"
#endif
#ifndef MyIconFile
  #define MyIconFile "one4all.ico"
#endif
#ifndef MyLicenseFile
  #define MyLicenseFile "..\..\LICENSE"
#endif

[Setup]
AppId={{7B4D2E89-3C1A-4F6B-9E2D-5A8C1F4E7B23}
AppName=One4All
AppVersion={#MyAppVersion}
AppVerName=One4All {#MyAppVersion}
AppPublisher=Lawrence Tang
AppPublisherURL=https://github.com/ltang89/snagpak_One4All
AppSupportURL=https://github.com/ltang89/snagpak_One4All/issues
AppUpdatesURL=https://github.com/ltang89/snagpak_One4All/releases
DefaultDirName={autopf}\One4All
DefaultGroupName=One4All
DisableProgramGroupPage=yes
LicenseFile={#MyLicenseFile}
OutputDir={#MyOutputDir}
OutputBaseFilename=One4All-{#MyAppVersion}-windows-x64-setup
SetupIconFile={#MyIconFile}
UninstallDisplayIcon={app}\One4All.exe
; Windows 10 and Windows 11 (64-bit)
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Per-user install by default (no admin UAC prompt required); admins may still choose All Users
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "autostart"; Description: "Start One4All automatically when Windows starts"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "{#MySourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\One4All"; Filename: "{app}\One4All.exe"
Name: "{autodesktop}\One4All"; Filename: "{app}\One4All.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "One4All"; ValueData: """{app}\One4All.exe"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\One4All.exe"; Description: "{cm:LaunchProgram,One4All}"; Flags: nowait postinstall skipifsilent
