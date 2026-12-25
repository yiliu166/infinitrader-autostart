; Inno Setup 7. UTF-8 with BOM.
; One exe path, empty account and password, start time defaults to 08:30 and can be changed.

#ifndef Stage
  #error Stage path is required. Compile with ISCC /DStage=...
#endif

#define AppName "无限易定时启动"
#define AppVersion "1.0"

[Setup]
AppId={{B8D4F2C3-5A20-4D1B-8C7F-3E6A9B2D1F88}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=无限易
DefaultDirName={localappdata}\InfiniAutoStartV2
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\发布
OutputBaseFilename=无限易定时启动_安装
SetupLogging=no
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#AppName}
CloseApplications=no
RestartApplications=no
MinVersion=10.0

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Messages]
WelcomeLabel1=欢迎安装无限易定时启动
WelcomeLabel2=下一步填写你自己的登录账号和密码。%n%n无限易路径已填好默认位置，如果这台电脑不是这个位置，直接改成 autoupdate.exe 的真实路径。%n%n启动时间默认 08:30，可以修改。只在工作日启动。
FinishedHeadingLabel=安装完成
FinishedLabel=工作日会按你填写的时间自动启动无限易并登录。%n%n请保持电脑开机，并且已经登录 Windows。

[Files]
Source: "{#Stage}\payload\*"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Stage}\redist\*"; DestDir: "{tmp}\v2_redist"; Flags: ignoreversion recursesubdirs createallsubdirs deleteafterinstall
Source: "finish_install.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "uninstall_tasks.ps1"; DestDir: "{app}"; Flags: ignoreversion

[UninstallRun]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\uninstall_tasks.ps1"""; Flags: runhidden; RunOnceId: "RemoveInfiniAutoStartV2"

[UninstallDelete]
Type: files; Name: "{app}\config.json"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\logs"

[Code]
var
  AccountPage: TWizardPage;
  AccountEdit, PasswordEdit, ExeEdit, TimeEdit: TNewEdit;

function SetEnvironmentVariable(lpName, lpValue: String): Boolean;
  external 'SetEnvironmentVariableW@kernel32.dll stdcall';

function NormalizeTime(const S: String): String;
var
  P, H, M: Integer;
  HS, MS: String;
begin
  Result := '';
  P := Pos(':', Trim(S));
  if P < 2 then
    Exit;
  HS := Trim(Copy(Trim(S), 1, P - 1));
  MS := Trim(Copy(Trim(S), P + 1, 8));
  H := StrToIntDef(HS, -1);
  M := StrToIntDef(MS, -1);
  if (H < 0) or (H > 23) or (M < 0) or (M > 59) or (Length(MS) < 1) then
    Exit;
  Result := Format('%.2d:%.2d', [H, M]);
end;

procedure BrowseExeClick(Sender: TObject);
var
  FileName: String;
begin
  FileName := ExeEdit.Text;
  if GetOpenFileName('选择 autoupdate.exe', FileName, ExtractFilePath(ExeEdit.Text),
       'autoupdate.exe|autoupdate.exe|程序|*.exe', 'exe') then
    ExeEdit.Text := FileName;
end;

procedure InitializeWizard;
var
  Note, L1, L2, L3, L4: TNewStaticText;
  BrowseBtn: TNewButton;
begin
  AccountPage := CreateCustomPage(wpWelcome,
    '填写账号和路径',
    '账号和密码是空的，请填写你自己的无限易登录账号和密码。');

  Note := TNewStaticText.Create(AccountPage);
  Note.Parent := AccountPage.Surface;
  Note.Caption :=
    '路径不对就直接改，或点「浏览」选 autoupdate.exe。' + #13#10 +
    '启动时间默认 08:30，可以改。只在工作日启动。';
  Note.AutoSize := False;
  Note.WordWrap := True;
  Note.Left := 0;
  Note.Top := 0;
  Note.Width := AccountPage.SurfaceWidth;
  Note.Height := ScaleY(40);

  L1 := TNewStaticText.Create(AccountPage);
  L1.Parent := AccountPage.Surface;
  L1.Caption := '账号';
  L1.Left := 0;
  L1.Top := ScaleY(52);
  L1.AutoSize := True;

  AccountEdit := TNewEdit.Create(AccountPage);
  AccountEdit.Parent := AccountPage.Surface;
  AccountEdit.Left := ScaleX(72);
  AccountEdit.Top := ScaleY(48);
  AccountEdit.Width := AccountPage.SurfaceWidth - ScaleX(72);
  AccountEdit.Text := '';

  L2 := TNewStaticText.Create(AccountPage);
  L2.Parent := AccountPage.Surface;
  L2.Caption := '密码';
  L2.Left := 0;
  L2.Top := ScaleY(84);
  L2.AutoSize := True;

  PasswordEdit := TNewEdit.Create(AccountPage);
  PasswordEdit.Parent := AccountPage.Surface;
  PasswordEdit.Left := AccountEdit.Left;
  PasswordEdit.Top := ScaleY(80);
  PasswordEdit.Width := AccountEdit.Width;
  PasswordEdit.PasswordChar := '*';
  PasswordEdit.Text := '';

  L3 := TNewStaticText.Create(AccountPage);
  L3.Parent := AccountPage.Surface;
  L3.Caption := '路径';
  L3.Left := 0;
  L3.Top := ScaleY(116);
  L3.AutoSize := True;

  BrowseBtn := TNewButton.Create(AccountPage);
  BrowseBtn.Parent := AccountPage.Surface;
  BrowseBtn.Caption := '浏览';
  BrowseBtn.Width := ScaleX(64);
  BrowseBtn.Height := ScaleY(23);
  BrowseBtn.Left := AccountPage.SurfaceWidth - BrowseBtn.Width;
  BrowseBtn.Top := ScaleY(110);
  BrowseBtn.OnClick := @BrowseExeClick;

  ExeEdit := TNewEdit.Create(AccountPage);
  ExeEdit.Parent := AccountPage.Surface;
  ExeEdit.Left := AccountEdit.Left;
  ExeEdit.Top := ScaleY(112);
  ExeEdit.Width := BrowseBtn.Left - ExeEdit.Left - ScaleX(8);
  ExeEdit.Text := 'C:\Program Files\InfiniTrader_WxyAllProgramBetaX64\autoupdate.exe';

  L4 := TNewStaticText.Create(AccountPage);
  L4.Parent := AccountPage.Surface;
  L4.Caption := '时间';
  L4.Left := 0;
  L4.Top := ScaleY(148);
  L4.AutoSize := True;

  TimeEdit := TNewEdit.Create(AccountPage);
  TimeEdit.Parent := AccountPage.Surface;
  TimeEdit.Left := AccountEdit.Left;
  TimeEdit.Top := ScaleY(144);
  TimeEdit.Width := ScaleX(80);
  TimeEdit.Text := '08:30';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Normalized: String;
begin
  Result := True;
  if CurPageID <> AccountPage.ID then
    Exit;
  if (Trim(AccountEdit.Text) = '') or (Trim(PasswordEdit.Text) = '') then
  begin
    MsgBox('请先填写账号和密码。', mbInformation, MB_OK);
    Result := False;
    Exit;
  end;
  if not FileExists(Trim(ExeEdit.Text)) then
  begin
    MsgBox('找不到这个无限易程序。请把路径改成这台电脑上的 autoupdate.exe。', mbError, MB_OK);
    Result := False;
    Exit;
  end;
  Normalized := NormalizeTime(TimeEdit.Text);
  if Normalized = '' then
  begin
    MsgBox('启动时间请填成 08:30 这样的 24 小时时间。', mbError, MB_OK);
    Result := False;
    Exit;
  end;
  TimeEdit.Text := Normalized;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpFinished then
    WizardForm.FinishedLabel.Caption :=
      '工作日 ' + TimeEdit.Text + ' 会自动启动无限易并登录。' + #13#10 + #13#10 +
      '请保持电脑开机，并且已经登录 Windows。' + #13#10 +
      '程序位置：' + #13#10 + ExpandConstant('{app}');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  Ok: Boolean;
begin
  if CurStep <> ssPostInstall then
    Exit;

  WizardForm.StatusLabel.Caption := '正在安装并登记工作日 ' + TimeEdit.Text + ' 的定时启动，请稍候...';
  WizardForm.ProgressGauge.Style := npbstMarquee;
  SetEnvironmentVariable('INFINI_ACCOUNT', Trim(AccountEdit.Text));
  SetEnvironmentVariable('INFINI_PASSWORD', Trim(PasswordEdit.Text));
  SetEnvironmentVariable('INFINI_EXE', Trim(ExeEdit.Text));
  SetEnvironmentVariable('INFINI_AT', Trim(TimeEdit.Text));
  try
    Ok := Exec('powershell.exe',
      '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\finish_install.ps1') +
      '" -Redist "' + ExpandConstant('{tmp}\v2_redist') + '"',
      ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode);
  finally
    SetEnvironmentVariable('INFINI_ACCOUNT', '');
    SetEnvironmentVariable('INFINI_PASSWORD', '');
    SetEnvironmentVariable('INFINI_EXE', '');
    SetEnvironmentVariable('INFINI_AT', '');
  end;
  WizardForm.ProgressGauge.Style := npbstNormal;
  if (not Ok) or (ResultCode <> 0) then
    MsgBox('安装没有完成。详情见：' + #13#10 + ExpandConstant('{app}\logs\install.log'), mbError, MB_OK);
end;
