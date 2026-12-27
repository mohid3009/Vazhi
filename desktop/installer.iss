; Built by desktop/installer.py, which passes Version, Base, Out and the size and SHA-256 of each model file.
; The program is inside Vazhi-Setup.exe. The model is too big for that, so setup downloads it,
; or takes it from its own folder when the three .bin files are there (a computer without internet).

[Setup]
AppId={{6B0E1C5E-6C0B-4C0B-9B0A-5E1F0B7C2D31}
AppName=Vazhi
AppVersion={#Version}
AppPublisher=Vazhi
AppPublisherURL=https://github.com/mohid3009/Vazhi
; No administrator needed, and the app must be able to write its cases next to itself.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Vazhi
DisableProgramGroupPage=yes
DisableDirPage=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
CloseApplications=no
Compression=lzma2/max
SolidCompression=yes
LZMANumBlockThreads=4
LZMAUseSeparateProcess=yes
WizardStyle=modern
SetupIconFile=icons\icon.ico
UninstallDisplayIcon={app}\vazhi.exe
InfoAfterFile=installed.txt
OutputDir={#Out}
OutputBaseFilename=Vazhi-Setup

[Tasks]
Name: desktopicon; Description: "Put Vazhi on the desktop"

[InstallDelete]
; An update must not leave old program files behind. Cases are in data, which is never touched.
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\ui"

[Files]
Source: "..\dist\Vazhi\*"; DestDir: "{app}"; Excludes: "\Start here.txt,\SHA256.txt,\models\*.gguf"; Flags: recursesubdirs ignoreversion
Source: "{src}\Vazhi-model-1.bin"; DestDir: "{app}\models"; ExternalSize: {#Size1}; Hash: "{#Hash1}"; Flags: external ignoreversion uninsneveruninstall; Check: Needs('{#Model}', '{#ModelSize}') and Beside('Vazhi-model-1.bin')
Source: "{src}\Vazhi-model-2.bin"; DestDir: "{app}\models"; ExternalSize: {#Size2}; Hash: "{#Hash2}"; Flags: external ignoreversion uninsneveruninstall; Check: Needs('{#Model}', '{#ModelSize}') and Beside('Vazhi-model-2.bin')
Source: "{src}\Vazhi-speech.bin"; DestDir: "{app}\models"; DestName: "{#Speech}"; ExternalSize: {#Size3}; Hash: "{#Hash3}"; Flags: external ignoreversion uninsneveruninstall; Check: Needs('{#Speech}', '{#Size3}') and Beside('Vazhi-speech.bin')
Source: "{#Base}/Vazhi-model-1.bin"; DestDir: "{app}\models"; DestName: "Vazhi-model-1.bin"; ExternalSize: {#Size1}; Hash: "{#Hash1}"; Flags: external download ignoreversion uninsneveruninstall; Check: Needs('{#Model}', '{#ModelSize}') and not Beside('Vazhi-model-1.bin')
Source: "{#Base}/Vazhi-model-2.bin"; DestDir: "{app}\models"; DestName: "Vazhi-model-2.bin"; ExternalSize: {#Size2}; Hash: "{#Hash2}"; Flags: external download ignoreversion uninsneveruninstall; Check: Needs('{#Model}', '{#ModelSize}') and not Beside('Vazhi-model-2.bin')
Source: "{#Base}/Vazhi-speech.bin"; DestDir: "{app}\models"; DestName: "{#Speech}"; ExternalSize: {#Size3}; Hash: "{#Hash3}"; Flags: external download ignoreversion uninsneveruninstall; Check: Needs('{#Speech}', '{#Size3}') and not Beside('Vazhi-speech.bin')

[Icons]
Name: "{userprograms}\Vazhi"; Filename: "{app}\vazhi.exe"
Name: "{userprograms}\Vazhi demo"; Filename: "{app}\vazhi.exe"; Parameters: "--demo"
Name: "{userdesktop}\Vazhi"; Filename: "{app}\vazhi.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\vazhi.exe"; Description: "Open Vazhi"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; Python leaves small cache files. The data folder is not listed: it holds real cases.
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\sample"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\models"
Type: filesandordirs; Name: "{app}\data-demo"
Type: dirifempty; Name: "{app}"

[Code]
function Needs(Name, Size: String): Boolean;
var Found: Int64;
begin
  Result := not FileSize64(ExpandConstant('{app}\models\') + Name, Found) or (IntToStr(Found) <> Size);
end;

function Beside(Name: String): Boolean;
begin
  Result := FileExists(ExpandConstant('{src}\') + Name);
end;

{ Windows does not let anyone write to a program that is running, or for a moment after it closes.
  64 lets others read the file meanwhile, as virus scanners do. }
function Open: Boolean;
var F: TFileStream; Exe: String; Tries: Integer;
begin
  Result := False;
  Exe := ExpandConstant('{app}\vazhi.exe');
  if not FileExists(Exe) then Exit;
  for Tries := 1 to 10 do
    try
      F := TFileStream.Create(Exe, fmOpenReadWrite or 64);
      F.Free;
      Result := False;
      Exit;
    except
      Result := True;
      Sleep(500);
    end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  if Open then Result := 'Vazhi is open. Close it, then try again.';
end;

function InitializeUninstall: Boolean;
begin
  Result := not Open;
  if not Result then SuppressibleMsgBox('Vazhi is open. Close it, then uninstall again.', mbError, MB_OK, IDOK);
end;

{ The model gets its real name only when it is whole. }
procedure CurStepChanged(Step: TSetupStep);
var A, B: TFileStream; Dir: String;
begin
  Dir := ExpandConstant('{app}\models\');
  if (Step <> ssPostInstall) or not FileExists(Dir + 'Vazhi-model-1.bin') then Exit;
  WizardForm.StatusLabel.Caption := 'Joining the model files...';
  A := TFileStream.Create(Dir + 'Vazhi-model-1.bin', fmOpenReadWrite);
  try
    B := TFileStream.Create(Dir + 'Vazhi-model-2.bin', fmOpenRead);
    try
      A.Seek(0, soFromEnd);
      A.CopyFrom(B, B.Size, 1048576);
    finally
      B.Free;
    end;
  finally
    A.Free;
  end;
  DeleteFile(Dir + 'Vazhi-model-2.bin');
  DeleteFile(Dir + '{#Model}');
  if not RenameFile(Dir + 'Vazhi-model-1.bin', Dir + '{#Model}') then
    RaiseException('The model files could not be joined. Run setup again.');
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if (Step = usPostUninstall) and DirExists(ExpandConstant('{app}\data')) then
    SuppressibleMsgBox('Your cases were not deleted. They are in:' + #13#10 + ExpandConstant('{app}\data'), mbInformation, MB_OK, IDOK);
end;
