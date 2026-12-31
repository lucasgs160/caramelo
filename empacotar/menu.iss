; Os itens do botão direito no Explorador, só para esta conta do Windows. Incluído por caramelo.iss, dentro de [Registry].
; As ações e as extensões têm de ser as de editor\pedidos.py.
; Valem para o tipo de arquivo, seja qual for o leitor padrão. No Windows 11 eles ficam em "Mostrar mais opções": no menu
; novo só entram programas com pacote assinado.
; - NeverDefault: nenhum deles pode virar o que o duplo clique faz.
; - MultiSelectModel "Player": sem ele, o item some com mais de 15 arquivos. "Single": só com um.
; - CarameloMenu.exe (menu\Menu.cs) reúne os escolhidos: o Windows abre o programa uma vez para cada um.
; - deletekey: a instalação refaz os itens, sem deixar os que uma versão anterior tinha.
#define Tipo(str Ext) "Software\Classes\SystemFileAssociations\" + Ext
#define Chave(str Sub, str Nome, str Valor, str Flags = "") \
  "Root: HKA; Subkey: """ + Sub + """; ValueType: string; " + (Nome == "" ? "" : "ValueName: """ + Nome + """; ") + \
  "ValueData: """ + Valor + """" + (Flags == "" ? "" : "; Flags: " + Flags) + NewLine
#define Vazias(str Ext) \
  "Root: HKA; Subkey: """ + Tipo(Ext) + """; Flags: uninsdeletekeyifempty" + NewLine + \
  "Root: HKA; Subkey: """ + Tipo(Ext) + "\shell""; Flags: uninsdeletekeyifempty" + NewLine
#define Comando(str Sub, str Programa, str Acao) \
  Chave(Sub + "\command", "", """""{app}\" + Programa + """"" --fazer " + Acao + " """"%1""""")
#define Item(str Sub, str Titulo, str Quantos) \
  Chave(Sub, "MUIVerb", "{cm:" + Titulo + "}", "deletekey uninsdeletekey") + \
  Chave(Sub, "Icon", "{app}\Caramelo.exe,0") + \
  Chave(Sub, "MultiSelectModel", Quantos) + \
  Chave(Sub, "NeverDefault", "")
#define Varios(str Ext, str Titulo) \
  Vazias(Ext) + Item(Tipo(Ext) + "\shell\CarameloJuntar", Titulo, "Player") + Comando(Tipo(Ext) + "\shell\CarameloJuntar", "_internal\CarameloMenu.exe", "juntar")
#define SoUm(str Ordem, str Titulo, str Acao) \
  Chave(Tipo(".pdf") + "\shell\Caramelo\shell\" + Ordem, "MUIVerb", "{cm:" + Titulo + "}") + Comando(Tipo(".pdf") + "\shell\Caramelo\shell\" + Ordem, "Caramelo.exe", Acao)

#emit Varios(".pdf", "MenuJuntar")
; um item com outros dentro: SubCommands vazio manda procurar os de dentro em "shell"
#emit Item(Tipo(".pdf") + "\shell\Caramelo", "MenuCaramelo", "Single")
#emit Chave(Tipo(".pdf") + "\shell\Caramelo", "SubCommands", "")
#emit SoUm("1", "MenuCompactar", "compactar")
#emit SoUm("2", "MenuImagens", "imagens")
#emit SoUm("3", "MenuExtrair", "extrair")
#emit SoUm("4", "MenuFormato", "formato")
#emit Varios(".png", "MenuParaPDF")
#emit Varios(".jpg", "MenuParaPDF")
#emit Varios(".jpeg", "MenuParaPDF")
#emit Varios(".bmp", "MenuParaPDF")
#emit Varios(".gif", "MenuParaPDF")
#emit Varios(".webp", "MenuParaPDF")
#emit Varios(".tif", "MenuParaPDF")
#emit Varios(".tiff", "MenuParaPDF")
