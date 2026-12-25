; Troca segura do programa. A versão antiga só é apagada depois de a nova estar inteira no lugar: se a instalação
; falhar ou for interrompida, a antiga volta. Incluído por caramelo.iss e pelo teste (testes\troca_teste.iss).
[Code]
var
  Guardou, Completou: Boolean;

function Peca(I: Integer): String;
begin
  case I of
    0: Result := '_internal';
    1: Result := 'licencas';
  else
    Result := 'Caramelo.exe';
  end;
end;

function Existe(Nome: String): Boolean;
begin
  Result := FileExists(Nome) or DirExists(Nome);
end;

// a troca terminou: o que ainda estiver em "anterior" é sobra, e não a versão a devolver
function Marca: String;
begin
  Result := ExpandConstant('{app}\anterior\terminou.txt');
end;

// Apaga a versão antiga depois da troca. O programa que acabou de fechar pode continuar preso por alguns segundos.
// A marca sai por último: enquanto houver sobra, a próxima instalação sabe o que ela é
function ApagarSobras: Boolean;
var
  I, K: Integer;
  Antes: String;
begin
  Antes := ExpandConstant('{app}\anterior\');
  for K := 1 to 25 do
  begin
    Result := True;
    for I := 0 to 2 do
      if Existe(Antes + Peca(I)) then
      begin
        if DirExists(Antes + Peca(I)) then
          DelTree(Antes + Peca(I), True, True, True)
        else
          DeleteFile(Antes + Peca(I));
        if Existe(Antes + Peca(I)) then
          Result := False;
      end;
    if Result then
    begin
      DelTree(ExpandConstant('{app}\anterior'), True, True, True);
      Exit;
    end;
    Sleep(200);
  end;
end;

// Tira a versão antiga do caminho. False se algum arquivo está em uso
function GuardarAntiga: Boolean;
var
  I, K: Integer;
  App, Antes: String;
begin
  Result := True;
  App := ExpandConstant('{app}\');
  Antes := App + 'anterior\';
  if FileExists(Marca) and not ApagarSobras then
  begin
    Result := False;
    Exit;
  end;
  Guardou := DirExists(Antes);
  for I := 0 to 2 do
    if Result and Existe(App + Peca(I)) then
    begin
      Guardou := True;
      ForceDirectories(Antes);
      if Existe(Antes + Peca(I)) then  // sobrou de uma troca que a falta de energia cortou: a inteira é a guardada
      begin
        if DirExists(App + Peca(I)) then
          Result := DelTree(App + Peca(I), True, True, True)
        else
          Result := DeleteFile(App + Peca(I));
      end
      else
        for K := 1 to 25 do  // o antivírus pode segurar um arquivo por um instante
        begin
          Result := RenameFile(App + Peca(I), Antes + Peca(I));
          if Result then
            Break;
          Sleep(100);
        end;
    end;
end;

// tira a peça nova, que ficou pela metade, e põe a antiga de volta. O antivírus pode prender um arquivo recém-copiado
function DevolverPeca(Nova, Antiga: String): Boolean;
var
  K: Integer;
begin
  Result := False;
  for K := 1 to 75 do
  begin
    if DirExists(Nova) then
      DelTree(Nova, True, True, True)
    else
      DeleteFile(Nova);
    Result := RenameFile(Antiga, Nova);
    if Result then
      Exit;
    Sleep(200);
  end;
end;

procedure DevolverAntiga;
var
  I: Integer;
  App, Antes: String;
  Faltou: Boolean;
begin
  if Completou or not Guardou then
    Exit;
  App := ExpandConstant('{app}\');
  Antes := App + 'anterior\';
  Faltou := False;
  for I := 0 to 2 do
    if Existe(Antes + Peca(I)) and not DevolverPeca(App + Peca(I), Antes + Peca(I)) then
      Faltou := True;
  RemoveDir(App + 'anterior');
  Guardou := False;
  if Faltou then  // o que falta continua guardado, e a próxima instalação o aproveita
    SuppressibleMsgBox('Outro programa está usando os arquivos do Caramelo, e ele pode não abrir. Reinicie o computador e instale de novo. ' +
      'Suas abas e configurações não foram afetadas.', mbError, MB_OK, IDOK);
end;

// aqui, e não em BeforeInstall: só nesta hora uma falha interrompe a instalação
procedure CurStepChanged(Passo: TSetupStep);
begin
  if Passo = ssInstall then
    while not GuardarAntiga do
    begin
      DevolverAntiga;
      if SuppressibleMsgBox('O Caramelo está aberto, ou outro programa está usando os arquivos dele. Feche-o e tente de novo.',
          mbError, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY then
        Abort;
    end;
  if Passo = ssPostInstall then
  begin
    Completou := True;
    if DirExists(ExpandConstant('{app}\anterior')) then
    begin
      SaveStringToFile(Marca, 'A troca de versão terminou. Esta pasta pode ser apagada.', False);
      ApagarSobras;
    end;
  end;
end;

// a atualização que não terminou devolve a pessoa ao Caramelo que ela já tinha
procedure DeinitializeSetup;
var
  Programa: String;
  R: Integer;
begin
  DevolverAntiga;
  Programa := ExpandConstant('{param:PROGRAMA|}');
  if not Completou and (ExpandConstant('{param:ATUALIZAR|0}') = '1') and FileExists(Programa) then
    Exec(Programa, '', '', SW_SHOWNORMAL, ewNoWait, R);
end;
