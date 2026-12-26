; Instalador do Caramelo, só para o usuário atual: não pede administrador. Use empacotar\gerar.py.
#define Dados "{localappdata}\Caramelo"
; o componente que desenha as miniaturas: o identificador está em miniaturas\Miniaturas.cs, e o segundo é o do Windows
#define Miniatura "{{6D3B7E52-0C41-4F0B-9B0E-3B1F5C7A2E10}"
#define TipoMiniatura "{{E357FCCD-A995-4576-B01F-234630154E96}"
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
; o Windows pode estar usando o da versão anterior: cada um tem nome próprio, e nenhum é escrito por cima
Source: "..\build\miniaturas\{#Miniaturas}"; DestDir: "{app}\miniaturas"; Flags: ignoreversion onlyifdoesntexist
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
Root: HKA; Subkey: "Software\Classes\Caramelo.PDF\DefaultIcon"; ValueType: string; ValueData: "{app}\_internal\editor\documento.ico"
; a primeira página como miniatura. Sem ela, ou quando ela falha, o Windows mostra o ícone acima.
; TypeOverlay vazio: o cachorro já está no desenho, sem outro do Windows por cima
Root: HKA; Subkey: "Software\Classes\Caramelo.PDF"; ValueType: string; ValueName: "TypeOverlay"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\CLSID\{#Miniatura}"; ValueType: string; ValueData: "Miniaturas do Caramelo"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\CLSID\{#Miniatura}\InprocServer32"; ValueType: string; ValueData: "{sys}\mscoree.dll"
Root: HKA; Subkey: "Software\Classes\CLSID\{#Miniatura}\InprocServer32"; ValueType: string; ValueName: "ThreadingModel"; ValueData: "Both"
Root: HKA; Subkey: "Software\Classes\CLSID\{#Miniatura}\InprocServer32"; ValueType: string; ValueName: "Class"; ValueData: "Miniatura"
Root: HKA; Subkey: "Software\Classes\CLSID\{#Miniatura}\InprocServer32"; ValueType: string; ValueName: "Assembly"; ValueData: "Miniaturas, Version=1.0.0.0, Culture=neutral, PublicKeyToken=null"
Root: HKA; Subkey: "Software\Classes\CLSID\{#Miniatura}\InprocServer32"; ValueType: string; ValueName: "RuntimeVersion"; ValueData: "v4.0.30319"
Root: HKA; Subkey: "Software\Classes\CLSID\{#Miniatura}\InprocServer32"; ValueType: string; ValueName: "CodeBase"; ValueData: "{code:EnderecoMiniaturas}"
Root: HKA; Subkey: "Software\Classes\Caramelo.PDF\ShellEx\{#TipoMiniatura}"; ValueType: string; ValueData: "{#Miniatura}"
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

// o .NET quer o caminho como é: com # e % escritos em código, ele não acha o arquivo
function EnderecoMiniaturas(Param: String): String;
begin
  Result := ExpandConstant('{app}\miniaturas\{#Miniaturas}');
  StringChangeEx(Result, '\', '/', True);
  Result := 'file:///' + Result;
end;

// Tira os componentes das versões anteriores. O que o Windows ainda estiver usando fica para a próxima vez
<event('CurStepChanged')>
procedure TirarMiniaturasAntigas(Passo: TSetupStep);
var
  F: TFindRec;
  Pasta: String;
begin
  Pasta := ExpandConstant('{app}\miniaturas\');
  if (Passo = ssPostInstall) and FindFirst(Pasta + 'Miniaturas-*.exe', F) then
  try
    repeat
      if CompareText(F.Name, '{#Miniaturas}') <> 0 then
        DeleteFile(Pasta + F.Name);
    until not FindNext(F);
  finally
    FindClose(F);
  end;
end;

function TemVersaoEmPasta: Boolean;
begin
  Result := FileExists(ExpandConstant('{src}\..\editor\__main__.py')) and FileExists(ExpandConstant('{src}\..\dados\sessao.json'))
    and not FileExists(ExpandConstant('{#Dados}\dados\sessao.json'));
end;

// O Windows segura por vários minutos o componente que usou. Ele não deixa apagar, mas deixa mudar de pasta: vai para a temporária
procedure TirarMiniaturas;
var
  F: TFindRec;
  Pasta: String;
begin
  Pasta := ExpandConstant('{app}\miniaturas\');
  if FindFirst(Pasta + 'Miniaturas-*.exe', F) then
  try
    repeat
      if not DeleteFile(Pasta + F.Name) then
        RenameFile(Pasta + F.Name, GenerateUniqueName(ExpandConstant('{%TEMP}'), '.exe'));
    until not FindNext(F);
  finally
    FindClose(F);
  end;
  RemoveDir(Pasta);
  RemoveDir(ExpandConstant('{app}'));
end;

procedure CurUninstallStepChanged(Passo: TUninstallStep);
begin
  if Passo = usPostUninstall then
    TirarMiniaturas;
  // o que é da pessoa só sai se ela disser que sim; sem ninguém para responder, fica
  if (Passo = usPostUninstall) and DirExists(ExpandConstant('{#Dados}')) and not UninstallSilent then
    if MsgBox('Apagar também as abas, as edições ainda não salvas e as configurações do Caramelo?' + #13#10#13#10 +
              'Os PDFs que você salvou não são apagados.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{#Dados}'), True, True, True);
end;
