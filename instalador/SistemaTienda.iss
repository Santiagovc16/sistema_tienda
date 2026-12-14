#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{F90D46E4-55B3-4BB3-B204-B40220FDC827}
AppName=Sistema Tienda
AppVersion={#AppVersion}
AppPublisher=Sistema Tienda
AppPublisherURL=https://github.com/Santiagovc16/sistema_tienda
AppSupportURL=https://github.com/Santiagovc16/sistema_tienda/issues
AppUpdatesURL=https://github.com/Santiagovc16/sistema_tienda/releases/latest
DefaultDirName={localappdata}\Programs\Sistema Tienda
PrivilegesRequired=lowest
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
SetupIconFile=..\recursos\SistemaTienda.ico
UninstallDisplayName=Sistema Tienda
UninstallDisplayIcon={app}\SistemaTienda.exe
OutputDir=..\dist
OutputBaseFilename=SistemaTienda-Instalador-x64
VersionInfoVersion={#AppVersion}.0
VersionInfoCompany=Sistema Tienda
VersionInfoDescription=Instalador de Sistema Tienda
VersionInfoProductName=Sistema Tienda
WizardStyle=modern
SolidCompression=yes
Compression=lzma2
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"; Flags: unchecked

[Files]
Source: "..\build\paquete\SistemaTienda\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Sistema Tienda"; Filename: "{app}\SistemaTienda.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\Sistema Tienda"; Filename: "{app}\SistemaTienda.exe"; WorkingDir: "{app}"; Tasks: escritorio

[Run]
Filename: "{app}\SistemaTienda.exe"; Description: "Abrir Sistema Tienda"; Flags: nowait postinstall skipifsilent
