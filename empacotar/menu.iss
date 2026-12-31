; Os itens do botão direito no Explorador, só para esta conta do Windows. Incluído por caramelo.iss, dentro de [Registry].
; As ações e as extensões têm de ser as de editor\pedidos.py.
; Valem para o tipo de arquivo, seja qual for o leitor padrão. No Windows 11 eles ficam em "Mostrar mais opções": no menu
; novo só entram programas com pacote assinado.
; Em um PDF, um item só, "Caramelo", com as funções dentro. Em uma imagem, a conversão direto, porque é uma função só.
; Com tipos misturados, vale o item do arquivo clicado, e a ação recebe todos.
; - NeverDefault: nenhum deles pode virar o que o duplo clique faz.
; - MultiSelectModel "Player": sem ele, o item some com mais de 15 arquivos. Dentro de "Caramelo" o Windows não esconde
;   nada pela quantidade: com vários PDFs, o app pergunta antes de abrir uma janela para cada um.
; - CarameloMenu.exe (menu\Menu.cs) reúne os escolhidos: o Windows abre o programa uma vez para cada um.
; - deletekey: a instalação refaz os itens, sem deixar os que uma versão anterior tinha.
#define Tipo(str Ext) "Software\Classes\SystemFileAssociations\" + Ext
#define Chave(str Sub, str Nome, str Valor, str Flags = "") \
  "Root: HKA; Subkey: """ + Sub + """; ValueType: string; " + (Nome == "" ? "" : "ValueName: """ + Nome + """; ") + \
  "ValueData: """ + Valor + """" + (Flags == "" ? "" : "; Flags: " + Flags) + NewLine
#define Vazias(str Ext) \
  "Root: HKA; Subkey: """ + Tipo(Ext) + """; Flags: uninsdeletekeyifempty" + NewLine + \
  "Root: HKA; Subkey: """ + Tipo(Ext) + "\shell""; Flags: uninsdeletekeyifempty" + NewLine
#define Comando(str Sub, str Acao) \
  Chave(Sub + "\command", "", """""{app}\_internal\CarameloMenu.exe"""" --fazer " + Acao + " """"%1""""")
#define Item(str Sub, str Titulo) \
  Chave(Sub, "MUIVerb", "{cm:" + Titulo + "}", "deletekey uninsdeletekey") + \
  Chave(Sub, "Icon", "{app}\Caramelo.exe,0") + \
  Chave(Sub, "MultiSelectModel", "Player") + \
  Chave(Sub, "NeverDefault", "")
#define Imagem(str Ext) \
  Vazias(Ext) + Item(Tipo(Ext) + "\shell\CarameloJuntar", "MenuParaPDF") + Comando(Tipo(Ext) + "\shell\CarameloJuntar", "juntar")
#define Dentro(str Ordem, str Titulo, str Acao) \
  Chave(Tipo(".pdf") + "\shell\Caramelo\shell\" + Ordem, "MUIVerb", "{cm:" + Titulo + "}") + Comando(Tipo(".pdf") + "\shell\Caramelo\shell\" + Ordem, Acao)

#emit Vazias(".pdf")
; um item com outros dentro: SubCommands vazio manda procurar os de dentro em "shell"
#emit Item(Tipo(".pdf") + "\shell\Caramelo", "MenuCaramelo")
#emit Chave(Tipo(".pdf") + "\shell\Caramelo", "SubCommands", "")
#emit Dentro("1", "MenuJuntar", "juntar")
#emit Dentro("2", "MenuCompactar", "compactar")
#emit Dentro("3", "MenuImagens", "imagens")
#emit Dentro("4", "MenuExtrair", "extrair")
#emit Dentro("5", "MenuFormato", "formato")
#emit Imagem(".png")
#emit Imagem(".jpg")
#emit Imagem(".jpeg")
#emit Imagem(".bmp")
#emit Imagem(".gif")
#emit Imagem(".webp")
#emit Imagem(".tif")
#emit Imagem(".tiff")
