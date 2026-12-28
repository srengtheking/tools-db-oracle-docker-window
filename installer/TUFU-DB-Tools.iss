; Built by scripts\build-installer.ps1, which passes AppVersion, Source (folder version of the program) and Output.
#ifndef AppVersion
  #error Use scripts\build-installer.ps1
#endif
#define Name "TUFU DB Tools"
#define Exe "TUFU-DB-Tools.exe"

[Setup]
; Never change AppId: Windows uses it to recognise an upgrade
AppId={{7C0F4B62-3B0E-4C53-9C5B-6E5B1C1C7A21}
AppName={#Name}
AppVersion={#AppVersion}
AppVerName={#Name} {#AppVersion}
AppPublisher=TUFU-DEV
VersionInfoVersion={#NumericVersion}
VersionInfoProductTextVersion={#AppVersion}
DefaultDirName={autopf}\{#Name}
DefaultGroupName={#Name}
DisableProgramGroupPage=yes
; Per user by default, without administrator rights. The first page (or /ALLUSERS) offers all users
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#Output}
OutputBaseFilename=TUFU-DB-Tools-{#AppVersion}-Windows-x64-Setup
SetupIconFile=..\assets\image\TUFU-DB-Tools-app.ico
UninstallDisplayIcon={app}\{#Exe}
UninstallDisplayName={#Name}
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
; A running backup must never be killed: setup waits until the program is closed
AppMutex=TUFU-DB-Tools-running
CloseApplications=no
SetupLogging=yes

[Tasks]
Name: desktopicon; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Program files of the previous version. Only when the folder really holds this program
Type: filesandordirs; Name: "{app}\_internal"; Check: IsOurFolder

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\{#Exe}"; Comment: "Oracle Management Studio"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Exe}"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\TUFU-DEV"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\TUFU-DEV\TUFU DB Tools"; ValueType: string; ValueName: "InstallType"; ValueData: "EXE"; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\TUFU-DEV\TUFU DB Tools"; ValueType: string; ValueName: "Version"; ValueData: "{#NumericVersion}"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#Exe}"; Description: "{cm:LaunchProgram,{#Name}}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; Removes only the Windows tasks that start this copy. The schedules themselves stay in the settings
Filename: "{app}\{#Exe}"; Parameters: "--release-schedules"; Flags: waituntilterminated; RunOnceId: "ReleaseSchedules"

[Code]
function IsOurFolder: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\{#Exe}'));
end;

function Stored(const Name: String): String;
begin
  Result := '';
  if not RegQueryStringValue(HKCU, 'Software\TUFU-DEV\TUFU DB Tools', Name, Result) then
    RegQueryStringValue(HKLM64, 'Software\TUFU-DEV\TUFU DB Tools', Name, Result);
end;

function InitializeSetup: Boolean;
var
  Old, New: Int64;
begin
  Result := True;
  if Stored('InstallType') = 'MSI' then
  begin
    SuppressibleMsgBox('{#Name} is already installed with the MSI package.' + #13#10 + 'Use the MSI to upgrade, or uninstall it first. Your settings are kept.', mbError, MB_OK, IDOK);
    Result := False;
  end
  else if StrToVersion(Stored('Version'), Old) and StrToVersion('{#NumericVersion}', New) and (ComparePackedVersion(Old, New) > 0) then
  begin
    SuppressibleMsgBox('A newer version of {#Name} is already installed.', mbError, MB_OK, IDOK);
    Result := False;
  end;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if (Step = usPostUninstall) and not UninstallSilent then
    MsgBox('Your settings, saved passwords, schedules, logs, backups and all Docker data were kept.' + #13#10 +
           'Settings: ' + ExpandConstant('{localappdata}\TUFU-DEV\TUFU DB Tools'), mbInformation, MB_OK);
end;
