; One application identity for both editions. Build both with build_release.bat.
#define AppName "BeatBar-Studio"
#define AppExe AppName + ".exe"
#define Home "https://github.com/Tez192780/BeatBar-Studio"
#ifndef Edition
  #define Edition "Full"
#endif
#if Edition != "Full" && Edition != "Lite"
  #error Edition must be Full or Lite
#endif
#ifndef AppDir
  #define AppDir SourcePath + "..\dist\" + AppName
#endif
#ifndef AppVersion
  #define VersionSource FileOpen(SourcePath + "..\rbar\__init__.py")
  #define VersionLine ""
  #sub NextLine
    #expr VersionLine = FileRead(VersionSource)
  #endsub
  #for {VersionLine = ""; !FileEof(VersionSource) && Pos("__version__ = ", VersionLine) != 1; 0} NextLine
  #expr FileClose(VersionSource)
  #define AppVersion Copy(VersionLine, 16, Len(VersionLine) - 16)
#endif

[Setup]
AppId={{B40D425F-2CA3-40D8-9167-D2AB6ACCA408}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion} {#Edition}
AppPublisher=Tez192780
AppPublisherURL={#Home}
AppSupportURL={#Home}/issues
AppUpdatesURL={#Home}/releases
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#AppName} {#Edition} Setup
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=no
DisableWelcomePage=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
ChangesAssociations=yes
CloseApplications=yes
RestartApplications=no
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName} {#AppVersion} {#Edition}
#if VER >= EncodeVer(6, 6, 0)
WizardStyle=modern dynamic
#else
WizardStyle=modern
#endif
WizardImageFile=wizard.bmp
WizardSmallImageFile=header.bmp
WizardImageStretch=yes
ShowLanguageDialog=auto
LanguageDetectionMethod=uilanguage
Compression=lzma2/normal
SolidCompression=yes
OutputDir=..\dist\release
OutputBaseFilename={#AppName}-v{#AppVersion}-Win64-Setup-{#Edition}

[Languages]
#if FileExists(CompilerPath + "Languages\English.isl")
; Chinese-localized installations use Default.isl for Simplified Chinese.
Name: "en"; MessagesFile: "compiler:Languages\English.isl"
Name: "zh"; MessagesFile: "compiler:Default.isl"
#else
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "zh"; MessagesFile: "..\build\ChineseSimplified.isl"
#endif
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"

[CustomMessages]
en.DeleteSettings=Delete the shared settings for the current user? This also resets preferences in portable copies.%n%n%1
zh.DeleteSettings=删除当前用户的共享配置吗？便携版也会恢复默认设置。%n%n%1
ja.DeleteSettings=現在のユーザーの共有設定を削除しますか？ポータブル版の設定も初期化されます。%n%n%1
en.DeleteFailed=Could not delete %1.
zh.DeleteFailed=无法删除 %1。
ja.DeleteFailed=%1 を削除できませんでした。
en.LiteInfo=Lite uses external FFmpeg and FFprobe. Select ffmpeg.exe in Settings if needed. Upgrading from Full removes the bundled tools.
zh.LiteInfo=Lite 版使用外部 FFmpeg 和 FFprobe，可在设置中指定 ffmpeg.exe。由 Full 版切换到 Lite 版会移除随包工具。
ja.LiteInfo=Lite 版は外部の FFmpeg と FFprobe を使用します。必要に応じて設定で ffmpeg.exe を指定してください。Full 版から切り替えると同梱ツールは削除されます。

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"
Name: "project"; Description: "{cm:AssocFileExtension,{#AppName},.rbarproj}"
Name: "style"; Description: "{cm:AssocFileExtension,{#AppName},.rbarstyle}"; Flags: unchecked

[Files]
Source: "{#AppDir}\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppDir}\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
#if Edition == "Full"
Source: "{#AppDir}\ffmpeg\bin\ffmpeg.exe"; DestDir: "{app}\ffmpeg\bin"; Flags: ignoreversion
Source: "{#AppDir}\ffmpeg\bin\ffprobe.exe"; DestDir: "{app}\ffmpeg\bin"; Flags: ignoreversion
Source: "{#AppDir}\ffmpeg\LICENSE"; DestDir: "{app}\ffmpeg"; Flags: ignoreversion
Source: "{#AppDir}\ffmpeg\README.txt"; DestDir: "{app}\ffmpeg"; Flags: ignoreversion
#endif

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
#define public Ext "rbarproj"
#define public TaskName "project"
#sub Associate
Root: HKA; Subkey: "Software\Classes\.{#Ext}\OpenWithProgids"; ValueType: string; ValueName: "{#AppName}.{#Ext}"; ValueData: ""; Flags: uninsdeletevalue; Tasks: {#TaskName}
Root: HKA; Subkey: "Software\Classes\{#AppName}.{#Ext}"; ValueType: string; ValueData: "{#AppName} .{#Ext}"; Flags: uninsdeletekey; Tasks: {#TaskName}
Root: HKA; Subkey: "Software\Classes\{#AppName}.{#Ext}\DefaultIcon"; ValueType: string; ValueData: "{app}\{#AppExe},0"; Tasks: {#TaskName}
Root: HKA; Subkey: "Software\Classes\{#AppName}.{#Ext}\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: {#TaskName}
#endsub
#expr Associate
#expr Ext = "rbarstyle"
#expr TaskName = "style"
#expr Associate

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  SetPreviousData(PreviousDataKey, 'Edition', '{#Edition}');
  SetPreviousData(PreviousDataKey, 'AppDir', ExpandConstant('{app}'));
end;

#if Edition == "Lite"
var
  ReplacingFull: Boolean;

procedure InitializeWizard;
begin
  WizardForm.WelcomeLabel2.Caption := WizardForm.WelcomeLabel2.Caption + #13#10#13#10 + CustomMessage('LiteInfo');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Tools: String;
begin
  if CurStep = ssInstall then
    ReplacingFull := (GetPreviousData('Edition', '') = 'Full') and
      (CompareText(GetPreviousData('AppDir', ''), ExpandConstant('{app}')) = 0);
  if (CurStep = ssPostInstall) and ReplacingFull then begin
    Tools := ExpandConstant('{app}\ffmpeg');
    DeleteFile(Tools + '\bin\ffmpeg.exe');
    DeleteFile(Tools + '\bin\ffprobe.exe');
    DeleteFile(Tools + '\LICENSE');
    DeleteFile(Tools + '\README.txt');
    RemoveDir(Tools + '\bin');
    RemoveDir(Tools);
  end;
end;
#endif

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  SettingsFile: String;
begin
  if (CurUninstallStep <> usPostUninstall) or UninstallSilent then Exit;
  SettingsFile := ExpandConstant('{userappdata}\{#AppName}\rbar_settings.json');
  if FileExists(SettingsFile) then
    if MsgBox(FmtMessage(CustomMessage('DeleteSettings'), [SettingsFile]),
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = idYes then
      if not DeleteFile(SettingsFile) then
        MsgBox(FmtMessage(CustomMessage('DeleteFailed'), [SettingsFile]), mbError, MB_OK);
end;
