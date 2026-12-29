; Instalator Windows (Inno Setup). Nie wymaga uprawnień administratora.
#ifndef Version
  #define Version "0.1.0"
#endif
[Setup]
AppId={{6B1D2E0C-3C0B-4A59-9B0E-5D2C7F4F1A77}
AppName=Kombajn PDF
AppVersion={#Version}
AppVerName=Kombajn PDF {#Version}
DefaultDirName={autopf}\Kombajn PDF
DefaultGroupName=Kombajn PDF
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=KombajnPDF-{#Version}-instalator
SetupIconFile=..\build\kombajn.ico
UninstallDisplayIcon={app}\KombajnPDF.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
CloseApplications=yes

[Languages]
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\KombajnPDF\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Kombajn PDF"; Filename: "{app}\KombajnPDF.exe"
Name: "{autodesktop}\Kombajn PDF"; Filename: "{app}\KombajnPDF.exe"; Tasks: desktopicon
; prawy klik na kilku plikach > Wyślij do
Name: "{usersendto}\Połącz w Kombajn PDF"; Filename: "{app}\KombajnPDF.exe"; Parameters: "--merge"

[Registry]
; pozycja w „Otwórz za pomocą”, bez zmiany programu domyślnego
Root: HKA; Subkey: "Software\Classes\KombajnPDF.Dokument"; ValueType: string; ValueData: "Dokument PDF"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\KombajnPDF.Dokument\shell\open\command"; ValueType: string; ValueData: """{app}\KombajnPDF.exe"" ""%1"""
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "KombajnPDF.Dokument"; ValueData: ""; Flags: uninsdeletevalue

[Run]
Filename: "{app}\KombajnPDF.exe"; Description: "{cm:LaunchProgram,Kombajn PDF}"; Flags: nowait postinstall skipifsilent
