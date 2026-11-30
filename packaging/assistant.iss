; Inno Setup 6：Character-to-Spine Assistant 安裝程式。由 scripts/release/build_assistant.py 以
; ISCC /DAppVersion=<版本> /DSourceDir=<onedir> /DOutputDir=<輸出> 呼叫。
; Inno Setup 6 沒有內建繁體中文語言檔（ChineseTraditional.isl 屬非官方翻譯），精靈介面用預設英文；
; 捷徑與工作項目的文字以下方 [CustomMessages] 提供中文。
#ifndef AppVersion
  #error 需要 /DAppVersion
#endif
#ifndef SourceDir
  #error 需要 /DSourceDir（PyInstaller 的 onedir 資料夾）
#endif
#ifndef OutputDir
  #define OutputDir "."
#endif

[Setup]
AppId={{6B1E3C1A-5A0E-4C6F-9D52-C25A0A5157A1}
AppName=Character-to-Spine Assistant
AppVersion={#AppVersion}
AppPublisher=Character-to-Spine
DefaultDirName={localappdata}\Programs\Character-to-Spine Assistant
DefaultGroupName=Character-to-Spine Assistant
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline
DisableDirPage=no
UsePreviousAppDir=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=Character-to-Spine-Assistant-v{#AppVersion}-Setup
UninstallDisplayIcon={app}\Character-to-Spine-Assistant.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[CustomMessages]
DesktopIcon=建立桌面捷徑
ShortcutGroup=捷徑：
LaunchApp=啟動 Character-to-Spine Assistant

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"; GroupDescription: "{cm:ShortcutGroup}"; Flags: unchecked

[Files]
; onedir 已含 licenses\（LGPLv3、GPLv3、Python 與各第三方套件的授權全文，build_assistant.py 收集）
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
; 捷徑的開始位置：沒選輸出位置時新專案建在這裡（不是程式資料夾）；解除安裝不刪，使用者的專案留著
Name: "{userdocs}\Character-to-Spine"; Flags: uninsneveruninstall

[Icons]
Name: "{autoprograms}\Character-to-Spine Assistant"; Filename: "{app}\Character-to-Spine-Assistant.exe"; WorkingDir: "{userdocs}\Character-to-Spine"
Name: "{autodesktop}\Character-to-Spine Assistant"; Filename: "{app}\Character-to-Spine-Assistant.exe"; WorkingDir: "{userdocs}\Character-to-Spine"; Tasks: desktopicon

[Run]
Filename: "{app}\Character-to-Spine-Assistant.exe"; WorkingDir: "{userdocs}\Character-to-Spine"; Description: "{cm:LaunchApp}"; Flags: nowait postinstall skipifsilent

; 解除安裝只移除 [Files] 裝進 {app} 的檔案與捷徑；%APPDATA%\character-to-spine、
; %LOCALAPPDATA%\character-to-spine、文件\Character-to-Spine 與使用者的專案資料夾都不在此列，刻意不寫 [UninstallDelete]。
