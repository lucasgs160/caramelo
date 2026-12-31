; Instalador de brinquedo para test_instalador.py: usa a mesma troca do verdadeiro e não registra nada no Windows.
[Setup]
AppId=CarameloTesteDeTroca
AppName=Teste de troca
AppVersion=1
DefaultDirName={tmp}\nada
PrivilegesRequired=lowest
Uninstallable=no
AllowCancelDuringInstall=no
Compression=none
OutputBaseFilename=troca

[Files]
Source: "{#Novo}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; um arquivo que não existe: a instalação falha depois de já ter copiado os outros
Source: "{src}\nao-existe.txt"; DestDir: "{app}"; Flags: external; Check: Falhar

#include "..\empacotar\idiomas.iss"
#include "..\empacotar\troca.iss"
#ifdef ListaDeExtras
  #define PastaDosExtras "{param:PASTA|{tmp}\nada}"
  #include "..\empacotar\extras.iss"
#endif

[Code]
function Falhar: Boolean;
begin
  Result := ExpandConstant('{param:FALHAR|0}') = '1';
end;

function InitializeSetup: Boolean;
begin
  Result := ExpandConstant('{param:DESISTIR|0}') <> '1';
end;
