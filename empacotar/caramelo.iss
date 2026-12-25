; Instalador do Caramelo, só para o usuário atual: não pede administrador. Use empacotar\gerar.py.
#define Dados "{localappdata}\Caramelo"
[Setup]
AppId={{8C1F6A52-3D0B-4E57-9A7C-CA2A3E10F0DF}
AppName=Caramelo
AppVersion={#Versao}
AppVerName=Caramelo {#Versao}
VersionInfoVersion={#Versao}
DefaultDirName={autopf}\Caramelo
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\instalador
#ifdef Completo
OutputBaseFilename=Caramelo-{#Versao}-completo
#else
OutputBaseFilename=Caramelo-{#Versao}
#endif
SetupIconFile=..\editor\icone.ico
UninstallDisplayIcon={app}\Caramelo.exe
UninstallDisplayName=Caramelo
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
ChangesAssociations=yes
; troca.iss pede para fechar o programa antes de mexer em qualquer arquivo
CloseApplications=no
AllowCancelDuringInstall=no

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "trazer"; Description: "Trazer as abas, os recentes e as configurações do Caramelo que está na pasta ao lado"; Check: TemVersaoEmPasta
Name: "area"; Description: "Criar um atalho na Área de Trabalho"; Flags: unchecked

[UninstallDelete]
Type: filesandordirs; Name: "{app}\anterior"

[Files]
Source: "..\build\Caramelo\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#ifdef Completo
Source: "..\modelos\*.onnx"; DestDir: "{app}\modelos"; Flags: ignoreversion
#endif
; copia, sem tirar nada de lá, e nunca por cima do que já existe
Source: "{src}\..\dados\*"; DestDir: "{#Dados}\dados"; Flags: external recursesubdirs createallsubdirs onlyifdoesntexist skipifsourcedoesntexist uninsneveruninstall; Tasks: trazer
#ifndef Completo
Source: "{src}\..\modelos\*.onnx"; DestDir: "{#Dados}\modelos"; Flags: external onlyifdoesntexist skipifsourcedoesntexist uninsneveruninstall; Tasks: trazer
#endif

[Icons]
Name: "{autoprograms}\Caramelo"; Filename: "{app}\Caramelo.exe"; AppUserModelID: "Caramelo.LeitorPDF"
Name: "{autodesktop}\Caramelo"; Filename: "{app}\Caramelo.exe"; AppUserModelID: "Caramelo.LeitorPDF"; Tasks: area

[Registry]
; o tipo de arquivo
Root: HKA; Subkey: "Software\Classes\Caramelo.PDF"; ValueType: string; ValueData: "Documento PDF"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Caramelo.PDF\DefaultIcon"; ValueType: string; ValueData: "{app}\Caramelo.exe,0"
Root: HKA; Subkey: "Software\Classes\Caramelo.PDF\shell\open\command"; ValueType: string; ValueData: """{app}\Caramelo.exe"" ""%1"""
; "Abrir com"
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "Caramelo.PDF"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\Applications\Caramelo.exe"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "Caramelo"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Applications\Caramelo.exe\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\Applications\Caramelo.exe\shell\open\command"; ValueType: string; ValueData: """{app}\Caramelo.exe"" ""%1"""
; Configurações > Aplicativos padrão
Root: HKA; Subkey: "Software\Caramelo"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Caramelo\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "Caramelo"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Caramelo\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "Leitor e editor de PDF"
Root: HKA; Subkey: "Software\Caramelo\Capabilities"; ValueType: string; ValueName: "ApplicationIcon"; ValueData: "{app}\Caramelo.exe,0"
Root: HKA; Subkey: "Software\Caramelo\Capabilities\FileAssociations"; ValueType: string; ValueName: ".pdf"; ValueData: "Caramelo.PDF"
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "Caramelo"; ValueData: "Software\Caramelo\Capabilities"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\Caramelo.exe"; Description: "Abrir o Caramelo"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Caramelo.exe"; Flags: nowait; Check: Atualizando
Filename: "ms-settings:defaultapps?registeredAppUser=Caramelo"; Description: "Escolher o Caramelo como leitor padrão de PDF, na tela do Windows"; Flags: shellexec nowait postinstall skipifsilent unchecked

#include "troca.iss"

[Code]
// o próprio Caramelo chama com /ATUALIZAR=1, depois de baixar e conferir este instalador
function Atualizando: Boolean;
begin
  Result := ExpandConstant('{param:ATUALIZAR|0}') = '1';
end;

// a pasta do programa é trocada inteira: antes, ele precisa ter terminado de guardar tudo e saído
function InitializeSetup: Boolean;
var
  I: Integer;
begin
  Result := True;
  if not Atualizando then
    Exit;
  for I := 1 to 300 do
  begin
    if not CheckForMutexes('CarameloAberto') then
      Exit;
    Sleep(200);
  end;
  MsgBox('O Caramelo ainda está aberto. Feche-o e tente atualizar de novo.', mbError, MB_OK);
  Result := False;
end;

function TemVersaoEmPasta: Boolean;
begin
  Result := FileExists(ExpandConstant('{src}\..\editor\__main__.py')) and FileExists(ExpandConstant('{src}\..\dados\sessao.json'))
    and not FileExists(ExpandConstant('{#Dados}\dados\sessao.json'));
end;

procedure CurUninstallStepChanged(Passo: TUninstallStep);
begin
  // o que é da pessoa só sai se ela disser que sim; sem ninguém para responder, fica
  if (Passo = usPostUninstall) and DirExists(ExpandConstant('{#Dados}')) and not UninstallSilent then
    if MsgBox('Apagar também as abas, as edições ainda não salvas e as configurações do Caramelo?' + #13#10#13#10 +
              'Os PDFs que você salvou não são apagados.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{#Dados}'), True, True, True);
end;
