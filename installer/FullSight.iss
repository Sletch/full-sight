; Full Sight installer. Build it with installer\build.ps1, which stages the files and runs Inno Setup 6.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "Full Sight"

[Setup]
AppId={{6E1F3B52-9C4A-4D7E-8B21-5A0C7D93F4E6}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Sletch
AppPublisherURL=https://github.com/Sletch/full-sight
AppSupportURL=https://github.com/Sletch/full-sight/issues
AppUpdatesURL=https://github.com/Sletch/full-sight/releases
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} {#AppVersion} Setup
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=FullSightSetup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#AppName} {#AppVersion}
CloseApplications=no

[Tasks]
Name: "startup"; Description: "Start Full Sight when I sign in (the engine runs in the background, no admin prompt each time)"
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\build\stage\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\FullSight.bat"; WorkingDir: "{app}"; Flags: runminimized; Comment: "Open the Full Sight dashboard"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\FullSight.bat"; WorkingDir: "{app}"; Flags: runminimized; Tasks: desktopicon

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installer\startup.ps1"" -Install"; Flags: runhidden; Tasks: startup; StatusMsg: "Setting Full Sight to start when you sign in..."
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installer\startup.ps1"" -RemoveTask"; Flags: runhidden; Tasks: not startup
Filename: "{app}\FullSight.bat"; WorkingDir: "{app}"; Description: "Open Full Sight now"; Flags: postinstall nowait skipifsilent runasoriginaluser shellexec runminimized

[UninstallRun]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installer\startup.ps1"" -Uninstall"; Flags: runhidden; RunOnceId: "FullSightUninstall"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\engine\__pycache__"

[Code]
procedure StopEngine();
var
  RC: Integer;
begin
  { Upgrades: stop a running Full Sight engine so its files can be replaced. }
  Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -Command "Stop-ScheduledTask -TaskName ''Full Sight'' -ErrorAction SilentlyContinue; ' +
    'Get-Process python, pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -like ''' + ExpandConstant('{app}') + '\*'' } | Stop-Process -Force"',
    '', SW_HIDE, ewWaitUntilTerminated, RC);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopEngine();
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Data := ExpandConstant('{app}\data');
    if DirExists(Data) then
      if SuppressibleMsgBox('Also delete Full Sight''s data?' + #13#10#13#10 +
        'That is the undo journal, backups and your settings, in ' + Data + '.' + #13#10#13#10 +
        'Choose No to keep them: installing Full Sight again picks them up.',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      begin
        DelTree(Data, True, True, True);
        RemoveDir(ExpandConstant('{app}'));
      end;
  end;
end;
