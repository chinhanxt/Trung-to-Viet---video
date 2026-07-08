#define AppName "Trung Việt ViDep"
#define AppVersion "0.1.0"
#define AppExeName "TrungVietViDep.exe"

[Setup]
AppId={{66C6D84E-6C78-47F2-A8D8-5566A817F5D4}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Trung Việt ViDep
DefaultDirName={localappdata}\TrungVietViDep
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist
OutputBaseFilename=TrungVietViDep-Setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
Uninstallable=yes
SetupLogging=yes

[Files]
Source: "work\TrungVietViDep.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "work\uv.exe"; DestDir: "{app}\setup"; Flags: ignoreversion
Source: "HUONG_DAN_SU_DUNG.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "package-manifest.json"; DestDir: "{app}\packaging\windows"; Flags: ignoreversion
Source: "requirements-windows.txt"; DestDir: "{app}\packaging\windows"; Flags: ignoreversion
Source: "install-runtime.ps1"; DestDir: "{app}\packaging\windows"; Flags: ignoreversion
Source: "self_check.py"; DestDir: "{app}\packaging\windows"; Flags: ignoreversion
Source: "..\..\backend\*"; DestDir: "{app}\backend"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__\*,*.pyc"
Source: "..\..\tools\rvc_webui_infer.py"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\..\Kokoro-Vietnamese-main\*"; DestDir: "{app}\Kokoro-Vietnamese-main"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: ".git\*,__pycache__\*,*.pyc"
Source: "..\..\tools\Retrieval-based-Voice-Conversion-WebUI\*"; DestDir: "{app}\tools\Retrieval-based-Voice-Conversion-WebUI"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: ".git\*,__pycache__\*,*.pyc"
Source: "..\..\RVC\v1.pth"; DestDir: "{app}\RVC"; Flags: ignoreversion
Source: "..\..\RVC\v1.index"; DestDir: "{app}\RVC"; Flags: ignoreversion
Source: "..\..\RVC\v2.pth"; DestDir: "{app}\RVC"; Flags: ignoreversion
Source: "..\..\RVC\v2.index"; DestDir: "{app}\RVC"; Flags: ignoreversion

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Chạy ứng dụng"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\setup"
Type: filesandordirs; Name: "{app}\cache"
Type: filesandordirs; Name: "{app}\bin"

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  PowerShell: String;
  Parameters: String;
begin
  if CurStep = ssPostInstall then
  begin
    PowerShell := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
    Parameters :=
      '-NoLogo -NoProfile -ExecutionPolicy Bypass -File "' +
      ExpandConstant('{app}\packaging\windows\install-runtime.ps1') +
      '" -InstallDir "' + ExpandConstant('{app}') + '"';
    if not Exec(PowerShell, Parameters, ExpandConstant('{app}'), SW_SHOW,
      ewWaitUntilTerminated, ResultCode) or (ResultCode <> 0) then
    begin
      MsgBox(
        'Cài runtime thất bại. Xem log tại: ' +
        ExpandConstant('{app}\logs\setup.log'),
        mbError,
        MB_OK
      );
      RaiseException('Runtime provisioning failed');
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usUninstall) and DirExists(ExpandConstant('{app}\output')) then
  begin
    if MsgBox('Xóa cả video trong thư mục output?', mbConfirmation, MB_YESNO) = IDYES then
      DelTree(ExpandConstant('{app}\output'), True, True, True);
  end;
end;
