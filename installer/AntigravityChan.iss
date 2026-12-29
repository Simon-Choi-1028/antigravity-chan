#define MyAppName "알림 허브 · 후부키 에디션 (Antigravity-chan)"
#define MyAppShort "Antigravity-chan"
#ifndef MyAppVersion
  #define MyAppVersion "1.5.0"
#endif
#define MyAppPublisher "Simon-Choi-1028"
#define MyAppURL "https://github.com/Simon-Choi-1028/antigravity-chan"
#define MyAppExeName "Antigravity-chan.exe"

[Setup]
AppId={{8F9D4A62-4C3B-4E1B-9E72-A1C4D6E8F021}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\{#MyAppShort}
DefaultGroupName={#MyAppShort}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=AntigravityChanSetup
SetupIconFile=app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
RestartApplications=yes

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕화면에 알림 허브 바로가기 만들기"; GroupDescription: "추가 옵션:"
Name: "startup"; Description: "Windows 시작 시 트레이에 자동 실행"; GroupDescription: "추가 옵션:"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal\models"
Type: filesandordirs; Name: "{app}\models"
Type: filesandordirs; Name: "{app}\_internal\app\web"
Type: filesandordirs; Name: "{app}\app\web"
Type: filesandordirs; Name: "{app}\custom_models"

[Files]
Source: "..\dist\Antigravity-chan\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\알림 허브 열기"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--panel"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\알림 허브 실행"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{group}\제거"; Filename: "{uninstallexe}"
Name: "{autodesktop}\알림 허브 열기"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--panel"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "AntigravityChan"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--panel"; Description: "설치 완료 후 알림 허브 열기"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#MyAppExeName}"; Flags: nowait runhidden skipifnotsilent

[Code]
procedure StopRunningDaemon();
var
  ExePath: string;
  ResultCode: Integer;
begin
  ExePath := ExpandConstant('{app}\{#MyAppExeName}');
  if FileExists(ExePath) then
  begin
    Exec(ExePath, '--quit', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    Sleep(400);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopRunningDaemon();
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  StopRunningDaemon();
  Result := True;
end;
