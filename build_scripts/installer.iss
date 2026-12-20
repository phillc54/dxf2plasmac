[Setup]
AppName=dxf2plasmac
AppVersion=1.0.0
DefaultDirName={autopf}\dxf2plasmac
DefaultGroupName=dxf2plasmac
OutputDir=..\dist
OutputBaseFilename=dxf2plasmac-setup
Compression=lzma
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "..\dist\dxf2plasmac\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs

[Icons]
Name: "{group}\dxf2plasmac"; Filename: "{app}\dxf2plasmac.exe"
Name: "{autodesktop}\dxf2plasmac"; Filename: "{app}\dxf2plasmac.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
