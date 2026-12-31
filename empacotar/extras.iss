[CustomMessages]
; As funções extras: uma página com uma caixa para cada uma, desmarcada, e o download antes de copiar o programa.
; Se ele falhar ou for cancelado, a instalação termina mesmo assim, e o Caramelo oferece baixar no primeiro uso.
; Incluído por caramelo.iss e pelo teste (testes\troca_teste.iss), que dizem em PastaDosExtras para onde eles vão.
; Uma instalação silenciosa não baixa nada, a não ser com /EXTRAS=fundo,elemento,formatos.
#include ListaDeExtras

[Code]
var
  PaginaExtras: TInputOptionWizardPage;
  Baixando: TDownloadWizardPage;
  Oferecidos: array of Integer;  // o extra de cada caixa

function TemArquivo(Pasta, Nome: String; Tamanho: Int64): Boolean;
var
  T: Int64;
begin
  Result := FileSize64(AddBackslash(Pasta) + Nome, T) and (T = Tamanho);
end;

// os baixados ficam na pasta da pessoa; os do instalador completo, na do programa
function TemNasPastas(Nome: String; T: Int64): Boolean;
begin
  Result := TemArquivo(ExpandConstant('{#PastaDosExtras}'), Nome, T) or TemArquivo(AddBackslash(WizardDirValue) + 'modelos', Nome, T);
end;

function FaltaArquivo(A: Integer): Boolean;
var
  E: Integer;
  T: Int64;
  Nome, Soma: String;
begin
  ArquivoDoExtra(A, E, Nome, T, Soma);
  Result := not TemNasPastas(Nome, T);
  DepoisDoArquivo(A, Nome, T);
  if Nome <> '' then
    Result := Result and not TemNasPastas(Nome, T);
end;

function FaltaExtra(E: Integer): Boolean;
var
  A, Dono: Integer;
  T: Int64;
  Nome, Soma: String;
begin
  Result := False;
  for A := 0 to ARQUIVOS - 1 do
  begin
    ArquivoDoExtra(A, Dono, Nome, T, Soma);
    if (Dono = E) and FaltaArquivo(A) then
      Result := True;
  end;
end;

<event('InitializeWizard')>
procedure MontarExtras;
var
  E: Integer;
begin
  PaginaExtras := CreateInputOptionPage(wpSelectTasks, CustomMessage('ExtrasTitulo'), CustomMessage('ExtrasLegenda'), CustomMessage('ExtrasTexto'), False, False);
  for E := 0 to EXTRAS - 1 do
    if FaltaExtra(E) then
    begin
      PaginaExtras.Add(CustomMessage('Extra' + IntToStr(E)));
      SetArrayLength(Oferecidos, GetArrayLength(Oferecidos) + 1);
      Oferecidos[GetArrayLength(Oferecidos) - 1] := E;
    end;
  Baixando := CreateDownloadPage(CustomMessage('ExtrasTitulo'), CustomMessage('ExtrasLegenda'), nil);
  Baixando.ShowBaseNameInsteadOfUrl := True;
end;

<event('ShouldSkipPage')>
function PularExtras(Pagina: Integer): Boolean;
begin
  Result := (Pagina = PaginaExtras.ID) and ((GetArrayLength(Oferecidos) = 0) or (ExpandConstant('{param:ATUALIZAR|0}') = '1'));
end;

function QuerExtra(E: Integer): Boolean;
var
  I: Integer;
begin
  Result := False;
  if WizardSilent then
    Result := Pos(',' + ChaveDoExtra(E) + ',', ',' + ExpandConstant('{param:EXTRAS|}') + ',') > 0
  else
    for I := 0 to GetArrayLength(Oferecidos) - 1 do
      if Oferecidos[I] = E then
        Result := PaginaExtras.Values[I];
end;

// um arquivo por vez: a falha de um não impede os outros. O que não chega igual ao original é recusado pelo SHA-256
<event('NextButtonClick')>
function BaixarExtras(Pagina: Integer): Boolean;
var
  A, E: Integer;
  T: Int64;
  Nome, Soma: String;
  Faltou: Boolean;
begin
  Result := True;
  if Pagina <> wpReady then
    Exit;
  Faltou := False;
  for A := 0 to ARQUIVOS - 1 do
  begin
    ArquivoDoExtra(A, E, Nome, T, Soma);
    if QuerExtra(E) and FaltaArquivo(A) and not Baixando.AbortedByUser then
    begin
      Baixando.Clear;
      Baixando.Add(EnderecoDoArquivo(A), Nome, Soma);
      Baixando.Show;
      try
        try
          Baixando.Download;
        except
          Log('Extra: ' + Nome + ': ' + GetExceptionMessage);
          Faltou := not Baixando.AbortedByUser;
        end;
      finally
        Baixando.Hide;
      end;
    end;
  end;
  if Faltou then
    SuppressibleMsgBox(CustomMessage('ExtrasFaltou'), mbInformation, MB_OK, IDOK);
end;

// o que foi escolhido aparece no resumo, antes de instalar
function UpdateReadyMemo(Espaco, Linha, Pessoa, Pasta, Tipo, Partes, Grupo, Tarefas: String): String;
var
  I: Integer;
  Lista: String;
begin
  Result := Pasta;
  if Tarefas <> '' then
    Result := Result + Linha + Linha + Tarefas;
  Lista := '';
  for I := 0 to GetArrayLength(Oferecidos) - 1 do
    if QuerExtra(Oferecidos[I]) then
      Lista := Lista + Linha + Espaco + CustomMessage('Extra' + IntToStr(Oferecidos[I]));
  if Lista <> '' then
    Result := Result + Linha + Linha + CustomMessage('ExtrasTitulo') + ':' + Lista;
end;
