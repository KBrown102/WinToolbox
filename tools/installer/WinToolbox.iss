; WinToolbox 安装包脚本（Inno Setup 6）
; 构建：python tools\build_installer.py
; 参数由构建脚本传入：MyAppVersion / MyAppDir（目录版产物）/ MySourceRoot（仓库根）

#define MyAppName "WildCode 系统优化工具"
#define MyAppShort "WinToolbox"
#define MyAppExeName "WinToolbox.exe"
#define MyPublisher "WildCode"
#define MyAppId "8F3C2B7A-4E1D-4C5B-9A20-6D7E1F0C3B55"

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0.0"
#endif
#ifndef MyAppDir
  #define MyAppDir "..\..\dist\WinToolbox"
#endif
#ifndef MySourceRoot
  #define MySourceRoot "..\.."
#endif

[Setup]
AppId={{{#MyAppId}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyPublisher}
AppSupportURL=https://github.com/
DefaultDirName={autopf}\{#MyAppShort}
DefaultGroupName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} {#MyAppVersion}
OutputDir={#MySourceRoot}\dist
OutputBaseFilename=WinToolbox-Setup-{#MyAppVersion}
SetupIconFile={#MySourceRoot}\assets\app.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no
AllowNoIcons=yes
DisableProgramGroupPage=yes
VersionInfoVersion={#MyAppVersion}
VersionInfoCompany={#MyPublisher}
VersionInfoDescription={#MyAppName} 安装程序
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}

[Languages]
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加图标："; Flags: unchecked

[Files]
Source: "{#MyAppDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Registry]
; 文件粉碎的右键菜单是程序运行时写的，装的时候不创建，卸载时整条删掉
Root: HKCU; Subkey: "Software\Classes\*\shell\WinToolboxShred"; Flags: uninsdeletekey dontcreatekey
Root: HKCU; Subkey: "Software\Classes\Directory\shell\WinToolboxShred"; Flags: uninsdeletekey dontcreatekey

[UninstallDelete]
; 只清程序目录里 Inno 没记录到的残留，配置目录 %APPDATA%\WildCodeToolbox 保留
Type: filesandordirs; Name: "{app}\logs"
