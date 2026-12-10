; Script de instalacao do Sistema de Denuncias v1.3
; Reconstruido a partir do Setup_SistemaDeDenuncias_v1.0.exe original (Inno Setup 6.7.0)

[Setup]
AppName=Sistema de Denuncias
AppId={{A3F1B2C4-D5E6-7F89-0A1B-2C3D4E5F6A7B}
AppVersion=1.3
AppPublisher=CRCDF
DefaultDirName={autopf}\Sistema de Denuncias
DefaultGroupName=Sistema de Denuncias
OutputBaseFilename=Setup_SistemaDeDenuncias_v1.3
UninstallDisplayIcon={app}\denuncia.ico
Compression=lzma2
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest
DisableDirPage=auto
DisableProgramGroupPage=auto
ChangesAssociations=no
ShowLanguageDialog=yes
WizardStyle=modern light
OutputDir=.\

[Files]
Source: "build\exe.win-amd64-3.13\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Run]
Filename: "{app}\SistemaDeDenuncias.exe"; Description: "{cm:LaunchProgram,Sistema de Denuncias}"; Flags: postinstall skipifsilent nowait

[Icons]
Name: "{group}\Sistema de Denuncias"; Filename: "{app}\SistemaDeDenuncias.exe"; IconFilename: "{app}\denuncia.ico";
Name: "{autodesktop}\Sistema de Denuncias"; Filename: "{app}\SistemaDeDenuncias.exe"; IconFilename: "{app}\denuncia.ico"; Tasks: desktopicon;

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}";

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl";
