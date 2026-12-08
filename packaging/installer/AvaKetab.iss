; AvaKetab Studio - Inno Setup 6.3+ script (compiled by packaging\build.ps1)
; Manual compile:  ISCC.exe /DMyAppVersion=1.0.0 /DSourceDir=..\..\dist\AvaKetab packaging\installer\AvaKetab.iss
;
; Installs per-user into %LOCALAPPDATA%\Programs\AvaKetab: NO administrator rights needed, and the
; program folder stays writable (models, cache and exports are stored next to the program).

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\AvaKetab"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif
#define MyAppName "AvaKetab Studio"
#define MyAppPublisher "AvaKetab Studio Contributors"

[Setup]
AppId={{73ADB71C-5BA8-4AA0-B90F-5BD1FEFD3214}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
VersionInfoVersion={#MyAppVersion}
DefaultDirName={autopf}\AvaKetab
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=AvaKetab-Setup-{#MyAppVersion}
SetupIconFile={#SourceDir}\icon.ico
UninstallDisplayIcon={app}\icon.ico
UninstallDisplayName={#MyAppName} {#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
LicenseFile={#SourceDir}\LICENSE
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "lanicon"; Description: "Also create a shortcut for LAN mode (other PCs/phones on the network)"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; config.ini / logs / cache / exports are user data and are never shipped
Source: "{#SourceDir}\*"; DestDir: "{app}"; Excludes: "config.ini,logs,cache_audio,exports,ambient_uploads,__pycache__"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\AvaKetab.bat"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Comment: "Persian text/document to audio"
Name: "{group}\{#MyAppName} (LAN)"; Filename: "{app}\AvaKetab-LAN.bat"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{group}\User guide (Persian)"; Filename: "{app}\docs\USER_GUIDE.fa.html"
Name: "{group}\Admin - IT guide (Persian)"; Filename: "{app}\docs\ADMIN_GUIDE.fa.html"
Name: "{group}\Settings (config.ini)"; Filename: "notepad.exe"; Parameters: """{app}\config.ini"""
Name: "{group}\Logs folder"; Filename: "{app}\logs"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\AvaKetab.bat"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Tasks: desktopicon
Name: "{autodesktop}\{#MyAppName} (LAN)"; Filename: "{app}\AvaKetab-LAN.bat"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Tasks: lanicon

[Dirs]
Name: "{app}\logs"
Name: "{app}\exports"

[Run]
; create config.ini from the defaults so the settings shortcut works right away
Filename: "{cmd}"; Parameters: "/c if not exist ""{app}\config.ini"" copy /y ""{app}\config.default.ini"" ""{app}\config.ini"""; Flags: runhidden
Filename: "{app}\AvaKetab.bat"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: postinstall nowait skipifsilent shellexec

[UninstallDelete]
; generated files, runtime and downloaded models are removed; exported audio in {app}\exports is KEPT
Type: filesandordirs; Name: "{app}\cache_audio"
Type: filesandordirs; Name: "{app}\logs"
Type: filesandordirs; Name: "{app}\ambient_uploads"
Type: filesandordirs; Name: "{app}\persian_tts\uploads"
Type: filesandordirs; Name: "{app}\persian_tts\model"
Type: filesandordirs; Name: "{app}\models"
Type: filesandordirs; Name: "{app}\runtime"
Type: files; Name: "{app}\config.ini"
Type: filesandordirs; Name: "{app}\__pycache__"
