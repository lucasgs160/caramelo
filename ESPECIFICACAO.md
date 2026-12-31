# Caramelo, leitor e editor de PDF para Windows: especificação

Situação em 23/12/2026: versão 1 construída, com a identidade Caramelo. Versões 2 e 3 por fazer.
Itens marcados com **(proposta)** são decisões minhas que você ainda não confirmou.

## 1. Abrir, guardar e fechar

- Vários PDFs no mesmo app, cada um em sua aba.
- Ao abrir o app, voltam as abas da última vez, na última página, já com as últimas edições.
- As edições ficam guardadas automaticamente em uma cópia de trabalho do app. O PDF original só muda quando você manda salvar.
- Fechar o **app** não pergunta nada: tudo volta na próxima abertura.
- Fechar uma **aba** com edições pendentes pergunta: Salvar, Salvar como, Não salvar ou Cancelar.
- A aba mostra um sinal quando há edições ainda não salvas no original.
- **(proposta)** Se o original for alterado por outro programa, o app avisa e oferece salvar como outro arquivo.
- **(proposta)** Se o original for movido ou apagado, a cópia de trabalho continua disponível e o app pede um novo local para salvar.
- A gravação é segura: uma falha no meio não corrompe o original.

As cópias de trabalho ficam no computador, com o conteúdo dos documentos. Fechar a aba remove a cópia.

## 2. Leitura

- Zoom, ajuste à largura e à página, rolagem contínua ou página a página.
- Selecionar e copiar texto, busca, miniaturas e sumário.
- Prévia de link interno (pronta, ainda não lançada): parar o mouse em uma citação, figura, tabela, nota, equação ou seção que seja link mostra o destino em um cartão, com o número da página. O clique continua levando até lá.
  - Não aparece em link externo nem em linha de sumário, que mostram só a dica. Vale com Selecionar e com a mão.
  - Referência: começa na citada e mostra as seguintes, só da coluna dela. Figura e tabela: inteiras, com a legenda acima ou abaixo.
  - Link que só diz a página, destino em branco ou em página girada: a página inteira, reduzida.
  - Esc fecha a prévia, sem sair da tela cheia; ela volta depois que o mouse sai do link.
  - A tarja de anonimizar ainda não salva já sai preta na prévia.
- Lista de marcações (pronta, ainda não lançada), na terceira aba do painel: marca-texto, marca-texto livre, sublinhado, riscado e comentários, inclusive os de outros programas. Caneta, formas, imagens e caixas de texto ficam fora.
  - Cada linha mostra a cor, o trecho e o comentário, na ordem de leitura da página. Clicar leva ao trecho e o seleciona; Delete apaga a marcação selecionada.
  - Filtros por cor e "Só com comentário". Cores muito parecidas contam como uma só, e aparecem no máximo oito.
  - O que está sob uma tarja de anonimizar ainda não salva não entra.
- Favoritos (prontos, ainda não lançados), acima do sumário: Ctrl+B ou botão direito na página. A miniatura ganha uma fita.
  - Sem nome próprio, o favorito é "Página N" e acompanha a posição dela. F2 ou o botão direito muda o nome; Delete retira.
  - Ficam gravados na própria página do PDF, sem mexer no sumário dele. Juntar outro PDF traz os favoritos dele.
- Dois PDFs lado a lado (pronto, ainda não lançado): botão direito em uma aba, "Abrir lado a lado", junta essa aba com a que está em uso. Na aba em uso, o menu lista as outras.
  - O lado em uso é o último clicado e tem uma linha caramelo no alto. As ferramentas, salvar, desfazer, zoom, página e o painel lateral são dele. A roda do mouse rola o lado em que está, sem trocar.
  - O clique que troca de lado já vale como clique na página. O painel só muda de lado depois que o gesto termina, para a página não sair de baixo do mouse.
  - As duas abas ficam juntas, unidas por uma borda, e a ordem delas é a dos lados. Ao arrastar uma, a outra acompanha. Outra aba aparece sozinha.
  - O menu das abas do par tem "Separar", "Trocar os lados" e "Fechar". Fechar um lado deixa o outro na janela inteira.
  - Com a tela dividida, um botão no rodapé também separa e volta a um PDF. Dois cliques na barra entre os lados dividem ao meio.
  - Com a janela abaixo de 900 pontos, aparece só o lado em uso.
  - Se os painéis não deixarem ao menos 200 pontos para a página do lado em uso, a divisória cede enquanto eles estiverem abertos e depois volta.
  - "Este PDF nos dois lados", no mesmo menu, abre outra vista do PDF, em uma aba ao lado. É um documento só: um histórico de desfazer e um salvar. Página, zoom e ferramenta são de cada lado. Fechar um dos lados não pergunta nada, e "Separar" fecha o que não está em uso.
  - "Rolar juntos", no menu do par, mantém a diferença de páginas do momento em que foi ligado. O PDF mais curto espera no fim. Zoom e mudança de largura não puxam o outro lado. Começa desligado, também ao reabrir o app.
  - Arrastar uma aba para a área de leitura divide a tela: ela fica na borda mais próxima (esquerda, direita, em cima ou embaixo), e a outra metade é do PDF que estava em uso antes. Uma sombra mostra os dois lugares. Esc cancela. Com um PDF só, ele vai para os dois lados.
  - "Pôr um em cima do outro" e "Pôr lado a lado", no menu do par, fazem o mesmo sem arrastar. Um em cima do outro aparece em qualquer tamanho de janela.
  - O par e a divisória voltam ao reabrir o app. O outro PDF é lido depois do que está em uso; se ele não abrir, o par se desfaz.
- Comparar dois PDFs (pronto, ainda não lançado; `editor/comparar.py` e `editor/janela_comparar.py`): "Comparar dois PDFs…", no menu do cachorro, ou "Comparar", no botão direito de uma aba.
  - Os dois ficam lado a lado: o da esquerda (ou de cima) é o de antes, e o outro, o de depois. Ao escolher, vale a ordem das abas: a da esquerda é o de antes, mesmo que a da direita esteja na tela. Um botão troca os dois.
  - **Palavras:** as que saíram ficam em vermelho e riscadas no de antes; as que entraram, em verde e sublinhadas no de depois. Um traço mostra, no outro PDF, o lugar delas. Maiúscula, acento e pontuação contam.
  - Não contam: a palavra que só mudou de linha ou de página, a partida por hífen no fim da linha e o número que acompanha a página. Um cabeçalho que mudou aparece uma vez só, com a quantidade de páginas.
  - Campos preenchidos e caixas de texto feitas no Caramelo entram na conta. Página escaneada sem texto fica de fora, com aviso.
  - **Visual:** contorna as áreas com outra aparência e mostra as páginas que só existem em um dos dois. Compara as páginas correspondentes no mesmo lugar: se um parágrafo entrou no alto, o que desceu também aparece como diferente. Duas digitalizações da mesma folha saem quase todas diferentes.
  - A lista, à direita, mostra cada diferença, separadas por página; em Visual, uma miniatura da folha mostra onde fica a área. Clicar nela, F7 ou Shift+F7 levam os dois lados ao lugar. A lista pode ser escondida e some com a janela abaixo de 900 pontos.
  - Os lados rolam juntos pelo conteúdo, mesmo com páginas a mais ou a menos. "Rolar juntos", no menu da aba, desliga isso.
  - Editar um dos PDFs, ou reconhecer o texto dele, refaz a comparação. Nada é gravado neles, e ao reabrir o app o par volta sem a comparação.
- Desfazer e refazer.
- Modo escuro na interface. **(proposta)** Opção separada para escurecer também a página, sem afetar impressão nem arquivo salvo.
- Funcionamento 100% offline, incluindo OCR e edição de imagem.

### PDFs grandes (livros acadêmicos)
- Só as páginas visíveis e as vizinhas são desenhadas. As demais carregam conforme a rolagem.
- Miniaturas e busca rodam em segundo plano, sem travar a leitura.
- A lista da busca mostra o trecho em volta de cada resultado.
- Tela cheia (F11): só a página e as opções da ferramenta. Esc ou F11 sai.
- Modo apresentação (pronto, ainda não lançado): Shift+F5, "Apresentar" no menu do cachorro ou a seta ao lado do botão de tela cheia. Começa na página atual.
  - Tela da plateia: uma página inteira por vez, em fundo preto. Clique, setas, espaço, Page Down e Page Up passam as páginas. Esc sai, e o PDF fica na página em que parou. Na última página, avançar não sai.
  - Com duas telas, a do app vira a do apresentador e a outra é a da plateia; um botão (ou T) troca. Com uma só, aparece a da plateia. "Tela do apresentador", no mesmo menu, abre a outra para escrever as anotações e ensaiar; com duas telas, ela nunca vai para a da plateia.
  - Tela do apresentador: página atual, próxima, tempo (com pausa e zerar), hora, anotações, comentários do PDF e miniaturas.
  - Comentários e anotações nunca aparecem para a plateia. As tarjas de anonimizar ainda não salvas cobrem o conteúdo nas duas telas.
  - Ponteiro (L): um ponto vermelho, nunca gravado. Um rastro curto o acompanha no movimento rápido, e fora da página ele fica na borda dela. Caneta (C) e marca-texto livre (G), cada um com quatro cores; Shift faz linha reta e Ctrl+Z desfaz o último passo da página, inclusive o de apagar todos os riscos. O cursor vira uma caneta ou um marca-texto, com a ponta na cor em uso. Em fundo escuro, onde o marca-texto comum não aparece, ele vira um traço largo e transparente. Ao sair com riscos, o app pergunta se guarda ou descarta; guardados, são marcações comuns, e um Ctrl+Z tira todos.
  - Com uma tela só, a da plateia tem botões semitransparentes no canto de baixo: página anterior e próxima, ponteiro, caneta, marca-texto, cores, desfazer, apagar os riscos, tela do apresentador e sair. Ficam invisíveis e só aparecem com o mouse a até 80 pontos deles. Ficam mais escuros sob o mouse e somem quando ele se afasta, para por 2,5 segundos perto deles ou está riscando. Em tela de toque, o primeiro toque ali só mostra os botões. A lista de atalhos (F1) diz onde eles ficam. Com duas telas, ficam só na do apresentador.
  - Anotações: uma por página, gravadas no PDF junto com os favoritos, e só o Caramelo mostra. Quando há alguma, a tela avisa que vão junto com o arquivo. "Cópia sem as anotações da apresentação", no menu Salvar, grava outra sem elas. Anonimizar também as limpa.
  - A janela do app não recebe mouse nem teclado enquanto a apresentação dura, e a tela do computador não apaga. Fechar o app no meio guarda tudo sem perguntar.
- A janela cabe em metade de uma tela de 1366 pontos; o que não cabe na barra vai para o menu "mais".
- A barra de ferramentas tem 39 pontos de altura e a de opções, 30. O painel lateral começa recolhido em cada abertura; F4 ou o primeiro botão da barra o mostra. As quatro abas são ícones, e só a aberta mostra o nome. A menor largura é a da aba de nome mais comprido, em qualquer idioma, e não muda ao trocar de aba.
- As edições são gravadas separadas do PDF, para não regravar o livro inteiro a cada mudança.
- O OCR pode ser feito por intervalo de páginas, com pausa e retomada.
- Teste obrigatório da versão 1: abrir, rolar, buscar, marcar e salvar em um livro com mais de 1.000 páginas.

## 3. Impressão

- Caixa própria com prévia, impressora, cópias, intervalo, frente e verso, orientação, escala, várias páginas por folha, livreto e tons de cinza.
- Botão "Propriedades da impressora" para recursos exclusivos do fabricante.
- Escolha entre imprimir com ou sem marcações.

## 4. Marcação e edição

- Marca-texto ajustado à altura da letra, para texto real ou reconhecido por OCR.
- Marca-texto livre, para imagens e páginas escaneadas.
- Sublinhar, riscar, desenhar à mão e comentar.
- Cores favoritas de marca-texto e de pincel.
- Caixa de texto, foto e formas.
- Para todos os objetos: alinhamento, distribuição, camadas, opacidade, rotação e agrupamento.
- **Anonimizar** (pronto): apaga o conteúdo do arquivo, e não só cobre. Ver a seção 6-B.

### Páginas
Inserir em branco, girar, reordenar, excluir, extrair, juntar e dividir.

### Editor de imagem (janela própria)
Abre ao colar uma imagem ou ao usar o botão de incluir imagem, antes de ela entrar na página. Também reabre com duplo clique, sem perder a imagem original.

- Recorte retangular, por formas, por desenho livre e por laço.
- Remoção de fundo (pronta). Em papel, gráfico ou outro fundo liso, some só a cor do fundo e os traços finos ficam; em fotos, um modelo separa o elemento principal.
- Recorte automático de um elemento (pronto): clicar nele para isolá-lo. Dá para marcar vários; o botão direito desmarca.
- Pincel para corrigir a seleção, restaurando ou apagando partes.
- **(proposta)** Girar, espelhar, brilho e contraste.
- **(proposta)** Botão "Inserir sem editar", para não atrasar quando não houver ajuste.

A remoção de fundo e o recorte automático usam modelos que rodam no computador. São as funções extras (`editor/extras.py`), fora do instalador comum: retirar o fundo de fotos (179 MB) e escolher um elemento (37 MB); o terceiro extra é o conversor de PDF/A e PDF/X (seção 7). A cada carga, o app confere se o arquivo é igual ao original; se não for, oferece baixar de novo. Cabelo, transparência e fundo parecido com o objeto podem exigir correção manual.

## 5. Espaço para assinatura

Substitui a assinatura dentro do app. Não há certificado digital nem imagem de assinatura.

- Insere linha, nome e CPF. Nome e CPF são obrigatórios.
- O CPF tem os dígitos verificadores conferidos.
- Aceita um ou vários signatários, lado a lado ou empilhados. **(proposta)** Campo opcional para cargo ou função.
- Acima da linha fica uma área reservada para o selo do gov.br. Ela aparece só durante a edição e não sai no PDF.
- O app verifica se há texto, imagem ou outro objeto nessa área. Se a assinatura for solta sobre conteúdo, ela vai para o espaço livre mais próximo. Se a página não tiver espaço, o app oferece criar outra.
- Antes de salvar, o app confere todos os espaços e oferece corrigir os que estiverem ocupados, pequenos ou girados.
- O app não consegue empurrar o texto que já existe no PDF para abrir espaço.
- Se o PDF já estiver assinado, o app avisa que editar pode invalidar a assinatura e oferece trabalhar em uma cópia.

**Medida da área:** o guia da UFRGS mostra a "Área da assinatura" do portal sobre a página. Medida em duas capturas de tela, ela ocupa cerca de 28% da largura. Em uma folha A4, isso dá perto de 6 cm de largura por 1,8 cm de altura. É uma estimativa por imagem, não uma medida oficial. O app reserva 7 × 2,5 cm. A medida é fixa: não pode ser diminuída na janela nem na página.

## 6. Formulários

### Preencher
- Formulários com campos.
- Formulários sem campos, escrevendo por cima.
- Formato XFA (antigo, da Adobe) fica de fora.

### Criar ou converter
- Detecção de linhas e quadros, com sugestão de campos para revisão.
- Tipos: texto, texto longo, data, caixa de seleção, opção única, lista suspensa, lista com seleção múltipla, botão e campo de assinatura.

### Configurações dos campos
- **Preenchimento automático:** data atual, valor padrão, cálculo entre campos.
- **Campos iguais:** o que se escreve em um aparece nos outros.
- **Alinhamento:** esquerda, centro ou direita, com fonte, tamanho, cor e ajuste automático do texto.
- **Impressão:** visível na tela e na impressão, só na tela ou só na impressão. Vale para botões que somem ao imprimir.
- **Listas:** itens editáveis, ordem e valor inicial.
- **Regras:** obrigatório, somente leitura, limite de caracteres e formatos como CPF, telefone, CEP, data e moeda.
- **(proposta)** Mostrar ou esconder um campo conforme a resposta de outro.
- **(proposta)** Ordem da tecla Tab, texto de ajuda e botão para limpar o formulário.

**Situação:** pronto. Detalhes decididos na construção:
- O botão Formulário alterna entre montar (só os campos podem ser mexidos) e preencher.
- A detecção não funciona em páginas digitalizadas, que são imagens: ali os campos são postos à mão.
- A data automática entra quando alguém começa a preencher, e não ao abrir, para o arquivo não ficar marcado como alterado.
- CPF, CNPJ ou data inválidos geram aviso e contorno vermelho, mas não impedem de continuar.
- Campos feitos em outro programa podem ser convertidos para edição; regras próprias que o app não conhece se perdem.

**Compatibilidade:** campos iguais, listas, alinhamento e visibilidade na impressão fazem parte do formato PDF. Cálculos, data automática e regras condicionais dependem de scripts, que muitos leitores ignoram.

## 6-B. Anonimizar

**Situação:** pronto. Atalho: A.
- **Seguir o texto:** arrastar como um marca-texto, na altura da letra, ou aplicar ao texto já selecionado.
- **Tarja livre:** desenhar um retângulo, para imagens e páginas escaneadas. Também está no menu Formas.
- **Buscar palavra:** marca todas as vezes em que ela aparece.
- Até salvar, a marcação é translúcida e pode ser desfeita. Ao salvar, o app explica o que vai sumir, sugere uma cópia e avisa onde o mesmo texto ainda aparece.
- São apagados: letras, pixels, desenhos, comentários, campos e links sob a área; texto oculto e alternativo; títulos do sumário e nomes de favoritos com o trecho apagado; versões antigas de imagens; e, se a pessoa quiser, autor, título, favoritos e outros dados.
- Depois de salvar, a cópia de trabalho e o desfazer também são substituídos.
- Se um desenho em curvas ou o texto não puder ser apagado só em parte, a página vira imagem, com o texto restante pesquisável. Desde a 1.3.1, isso é raro ao apagar um nome repetido, e o app não trata mais essa página como escaneada. PDFs salvos assim até a 1.3.0 continuam com a oferta de reconhecer o texto.
- O app relê as páginas antes de gravar. Se sobrar texto sob uma área, o salvamento é cancelado.
- Limites: anexos do PDF não são alterados, e o app não reconhece sozinho o que é dado pessoal.
- **Parte cortada:** o que um corte esconde continua no arquivo. O aviso antes de salvar diz em quantas páginas há parte cortada e procura nela o texto marcado ("3 (parte cortada)"). Vale também para o corte feito em outro programa.

## 6-A. Páginas escaneadas (OCR)

**Situação:** pronto. Usa o OCR em português do Windows, sem internet.
- Em um PDF escaneado, o app oferece reconhecer o PDF todo, só a página ou deixar para depois. Também está no menu Páginas e na busca.
- Roda em segundo plano, a partir da página aberta, e pode ser interrompido.
- Depois, buscar, copiar, marcar, sublinhar e riscar funcionam como em um PDF comum, inclusive em páginas tortas, giradas e deitadas.
- O texto é gravado invisível sob a imagem; a aparência da página não muda.
- Reconhecer texto conta como edição: o arquivo original só muda ao salvar. Em PDF assinado, o app pergunta antes.
- A busca ignora acentos e maiúsculas em qualquer PDF.
- Limites: "É" pode virar "E", sinais como "<" podem sumir e números precisam de conferência. Se o OCR do Windows não bastar, a alternativa é o Tesseract.

## 7. Ferramentas

- OCR em português.
- Compactar (pronto): gera uma cópia em três níveis e mostra o ganho antes de salvar.
- Senha para abrir (pronta): AES de 256 bits. Protege, troca ou retira, no próprio arquivo ou em uma cópia.
- Numerar páginas e marca-d'água (prontas): acompanham páginas inseridas, movidas ou excluídas e continuam editáveis ao reabrir. Em páginas extraídas, viram texto fixo.
- **Converter** (pronto): o botão da tela inicial reúne as conversões, que também estão no menu do Caramelo.
  - **PDF para imagens:** PNG ou JPG, de todas as páginas, da atual ou de um intervalo. Sem PDF aberto, o app pede o arquivo e não abre uma aba para ele.
  - **Extrair imagens** (pronto, ainda não lançado; `editor/extrair.py`): miniaturas com página e tamanho, todas marcadas, menos as que têm menos de 48 pontos em um dos lados. Sem imagens, a janela encolhe e mostra só a resposta.
    - Imagem repetida sai uma vez. As postas no app também saem. Desenho feito de linhas não é imagem.
    - A foto JPG em RGB ou cinza sai igual, byte a byte. Com transparência, cores invertidas ou formato raro, sai em PNG; a foto em CMYK sai em JPG RGB de qualidade alta. Imagem gravada dentro do próprio texto da página (rara e pequena) não é achada.
  - **Salvar em PDF/A ou PDF/X** (pronto, ainda não lançado; `editor/formatos.py` e `editor/converter.py`): PDF/A-2b (o padrão), PDF/A-1b e PDF/X-1a. Converte uma cópia, mostra o que mudou nela e só então pergunta onde salvar. Desistir do lugar não perde a conversão.
    - Usa o Ghostscript 10.08.1, um extra de 65 MB que ocupa 25 MB depois do primeiro uso. O instalador oficial é baixado e conferido, mas não executado: só a biblioteca sai de dentro dele.
    - Roda em outro processo, com progresso por página, e dá para cancelar. Foto de página inteira em PDF/X leva de 2 a 4 segundos por página.
    - Saem: senha, scripts, anexos, som e vídeo; em PDF/X, também links e comentários. Campos viram parte da página. A assinatura digital perde a validade.
    - PDF/A-1b e PDF/X-1a não aceitam transparência: a página que a tem pode virar imagem a 300 dpi, e a janela diz quais viraram, também quando nela só há desenho.
    - Em PDF/X, as medidas de corte e de sangria do original (TrimBox, ArtBox e BleedBox) são repostas na cópia: o Ghostscript as perde.
    - Se o conversor baixado estiver incompleto ou alterado, o app o retira e oferece baixar de novo.
    - Em PDF/X, o preto e o cinza escritos em RGB comum saem só na tinta preta. Os que usam perfil de cor próprio saem nas quatro. O perfil é o SWOP genérico do Ghostscript.
    - O app confere o número de páginas, o texto e se o arquivo se declara no formato. A norma inteira só é conferida nos testes.
  - **Imagens para PDF:** uma imagem por página, com miniaturas para mudar a ordem, girar e retirar. O PDF abre em uma aba nova, ainda não salvo.
    - Tamanho "Igual ao da imagem": a página tem a proporção exata da imagem, sem margem. O lado maior vai até 29,7 cm; a imagem de scanner, que informa a resolução, mantém o tamanho real. As resoluções de captura de tela (96, 144, 192, 216 e 288 pontos por polegada) e as acima de 9600, de microscópio, não contam.
    - A4, Carta (21,6 × 27,9 cm) e Ofício (21,6 × 35,6 cm): em pé ou deitada conforme a imagem, com margem de 1 cm, que pode ser trocada.
    - O JPEG entra como está, sem perder qualidade, só sem local, data, câmera e outros dados. As outras imagens entram sem perda. O fundo transparente fica branco.
    - Um TIFF com várias páginas vira várias páginas; se o arquivo estiver cortado, o aviso diz que faltaram. De uma imagem animada, entra só o primeiro quadro.
    - Uma imagem que não abre não impede as outras, e o aviso diz o nome dela. HEIC, o formato do iPhone, não é lido.
- **Cortar margens** (pronto, ainda não lançado; `editor/medidas.py` e `editor/janela_medidas.py`): quatro margens em milímetros ou a moldura arrastada na prévia, nas páginas todas, na atual ou nas selecionadas. "Tirar as margens vazias" mede o conteúdo e corta por igual.
  - Cortar esconde, não apaga: a janela diz isso e manda anonimizar antes de cortar. "Mostrar a parte cortada" desfaz o corte, também o feito em outro programa.
  - Precisa sobrar ao menos 1 cm de cada lado.
  - A janela já vem com a página ou as páginas para as quais o menu foi aberto; "Todas" é uma escolha. Vale também para mudar o tamanho.
- **Mudar o tamanho** (pronto, ainda não lançado): A3, A4, A5, Carta, Ofício, igual à página atual ou outra medida. O conteúdo aumenta ou diminui para caber, ou fica do mesmo tamanho no centro. Em outra medida, largura e altura valem como foram escritas, sem a escolha de orientação. Marcações, links, campos e objetos do app acompanham.
- **Páginas vazias ou repetidas** (pronto, ainda não lançado; `editor/repetidas.py`): compara a imagem das páginas, mostra as achadas em miniatura e exclui só as marcadas. Dá para desfazer. A página escaneada vazia é reconhecida mesmo com sujeira leve; duas digitalizações da mesma folha não contam como iguais.
- **Juntar em um PDF** (pronto, ainda não lançado; `editor/juntar.py`): "Juntar em um PDF…", no menu do cachorro e em "Converter", pede os PDFs e as imagens e abre a lista para mudar a ordem. É a mesma janela do botão direito no Explorador.
- **Achatar** (pronto, ainda não lançado; `editor/copias.py`): em uma cópia, marcações e campos passam a fazer parte da página. Os comentários saem, e também os arquivos anexados às páginas, com aviso.
- **Reparar** (pronto, ainda não lançado; `editor/reparar.py`): grava as páginas recuperadas em uma cópia, em outro processo, e diz quantas ficaram de fora ou perderam partes. Quando um PDF não abre e ainda tem conteúdo, o aviso oferece reparar.
- **Dados do arquivo** (pronto, ainda não lançado; `editor/dados.py`): título, autor, assunto e palavras-chave podem ser mudados e vão para o PDF ao salvar, nos dois lugares em que o formato os guarda. Datas, programa, versão e tamanho são só para ver. Anonimizar continua podendo apagá-los.
- **Pôster** (pronto, ainda não lançado; `editor/impressao.py`): na impressão, a página ocupa de 1 a 10 folhas de largura e quantas forem precisas de altura, com faixa de 0, 5, 10 ou 15 mm para colar. Em orientação automática, o app escolhe a que desperdiça menos papel.
    - Soltar imagens na tela inicial abre a mesma janela. Com um PDF aberto, soltar uma imagem continua a pô-la na página.

## 7-A. Idiomas

- App, instalador e site em português, inglês, espanhol e francês (pedido em 26/12/2026).
- Na primeira vez, o app segue o idioma do Windows; se for outro, usa o inglês. Quem já usava o Caramelo continua em português.
- A troca fica em Idioma, no menu do Caramelo, e vale ao abrir de novo. O app oferece reabrir na hora, com as mesmas abas.
- O texto em português é a chave da tradução, em `editor/idiomas`. Falta de tradução aparece em português e é acusada nos testes.
- Fora do português, o espaço para assinar pede nome, documento opcional e cargo, sem CPF nem gov.br. Assinaturas que já têm CPF não mudam.
- Os formatos dos campos de formulário são os brasileiros em todos os idiomas: data dia/mês/ano, vírgula nos decimais, R$, CPF, CNPJ, CEP e telefone.
- O reconhecimento de texto prefere o idioma do app e avisa quando o Windows não o tem.
- As novidades de cada versão são escritas também em `novidades/`, e vão assinadas no aviso de atualização.
- O site só pode ser publicado com os idiomas a partir da versão 1.3.0, a primeira do app que os tem. `site/gerar.py` confere.
- No site, a lista de idiomas no alto leva à mesma página no idioma escolhido, inclusive nos guias (pedido em 27/12/2026). A de erro é uma só, com os quatro idiomas. Falta de tradução impede gerar o site.

## 8. Fora do projeto

- Fluxogramas e infográficos: cancelados a pedido em 23/12/2026, por serem função de editor de texto ou de apresentação, e não de leitor e editor de PDF.
- Alterar o texto que já existe no PDF, assinatura digital dentro do app, exportar para Word, resumo dos trechos marcados, perfis de preenchimento, atalhos personalizáveis e pasta padrão. Os atalhos comuns do Windows, como Ctrl+S, funcionam normalmente.
- Em 28/12/2026, depois da comparação com outros leitores: leitura em voz alta, lupa, rolagem automática, busca em vários PDFs, camadas e anexos, carimbos, medição, exportar marcações, notas de áudio, sobrepor PDFs, cabeçalho e rodapé, editar o sumário, impressora virtual, operações em vários arquivos de uma vez, captura de tela e modelos de documento para assinar.

## 9. Etapas

1. **Versão 1:** abas e sessão, leitura, impressão, marcação, objetos, editor de imagem com recortes manuais, páginas, preenchimento de formulários, espaço para assinatura, modo escuro e exportar imagem.
2. **Versão 2:** criação de formulários (pronta), OCR (pronto), remoção de fundo (pronta), recorte automático (pronto), anonimizar, compactar, senha, numeração e marca-d'água (prontos).

## 10. Tecnologia (proposta)

Python com PySide6 (interface), PyMuPDF (PDF), o OCR do próprio Windows (pelo conector `winrt`) e modelos locais de imagem executados pelo `onnxruntime`: ISNet para o fundo e MobileSAM para escolher elementos, ambos Apache 2.0. Tudo foi testado com o Python 3.14 instalado.

- Em 24/12/2026 ficou decidido que o Caramelo será gratuito e de código aberto, sob a GNU AGPL 3 (`LICENSE`), a mesma do PyMuPDF. O nome e o cachorro são reservados (`MARCA.md`).
- Modelos de imagem com licença permissiva: BiRefNet (MIT), ISNet/DIS e U2-Net (Apache 2.0). O RMBG 2.0 da BRIA exige acordo pago para uso comercial, então será evitado.

### Instalador

- `empacotar/gerar.py` gera o programa e o instalador na pasta `instalador`. Precisa do PyInstaller e do Inno Setup 6. As versões das bibliotecas estão em `requisitos.txt` e `requisitos-dev.txt`.
- `empacotar/provar.py` confere o programa gerado e repete nele os ataques conhecidos. A versão fica em `editor/__init__.py` e aparece no fim do menu do Caramelo.
- `empacotar/assinar.py` assina a versão e pede a senha da chave. Ele cria `instalador/versao.json`, que é publicado junto com os instaladores. A chave secreta fica fora do projeto.
- O app consulta esse arquivo uma vez por dia e mostra o botão Atualizar. Ele confere a assinatura e o instalador, fecha, atualiza e abre de novo. O endereço do projeto fica em `CODIGO`, em `editor/__init__.py`; enquanto estiver vazio, a consulta fica desligada.
- Na troca de versão, a antiga só é apagada depois de a nova estar inteira no lugar; se a instalação falhar, ela volta (`empacotar/troca.iss`). Se outro programa, como o antivírus, prender um arquivo nessa hora, o instalador insiste por 15 segundos por peça. O instalador pede para fechar o Caramelo antes de começar.
- `assinar.py` recusa uma versão gerada sem o endereço do projeto em `CODIGO`, porque ela nunca procuraria a seguinte.
- Instala só para o usuário atual, sem administrador, registra o Caramelo para PDF e mostra o autor na lista de aplicativos do Windows. A escolha do padrão é da pessoa, nas Configurações do Windows.
- Registra também os itens do botão direito no Explorador, seja qual for o leitor padrão (`empacotar/menu.iss`): em PDFs, um item só, "Caramelo", com "Juntar em um PDF…", "Compactar…", "PDF para imagens…", "Extrair imagens…" e "Salvar em PDF/A ou PDF/X…" dentro; em imagens, "Converter em PDF com o Caramelo…". Com vários PDFs, "Juntar" reúne todos, e as outras funções perguntam antes de abrir uma janela para cada um. No Windows 11 eles ficam em "Mostrar mais opções", porque o menu novo só aceita programas com pacote assinado. Ficam no idioma da instalação e saem na desinstalação.
- Para juntar, o Windows abre o programa do item uma vez para cada arquivo escolhido, e abrir o Caramelo pode levar segundos. Por isso o item chama o `CarameloMenu.exe` (`empacotar/menu/Menu.cs`), de poucos KB: ele reúne os arquivos e abre o Caramelo uma vez, com a lista. Fica em `_internal`, para a atualização trocá-lo junto com o programa.
- Várias aberturas do Caramelo ao mesmo tempo dão uma janela só: a primeira vira a janela, e as outras entregam o que receberam e saem (`editor/local.py`).
- Instalado, o app guarda abas e configurações em `%LOCALAPPDATA%\Caramelo`. Atualizar ou desinstalar não apaga isso sem perguntar.

## 11. Pendências

1. Confirmar a medida do selo em um PDF realmente assinado pelo gov.br. Não impede a construção.

### Próxima versão

A 1.4.0 está construída, e as novidades dela já estão em `NOVIDADES.md` e em `novidades/`. Dos 13 itens de `decisoes/004-proximas-versoes.md`, só a cor do papel (4) ficou de fora: passou para a 2.0. Faltam a pendência 1 e as conferências à mão de `decisoes/002-testes.md`.

As funções extras (`decisoes/005-basico-e-extras.md`) também estão construídas. Falta rodar o instalador com elas em uma máquina de teste: neste computador, o antivírus apaga os instaladores de teste.

Pronto e ainda não lançado, com o texto proposto para as novidades:

- **Prévia de citação** (`editor/previa.py`):
  - pt: "Prévia de links: pare o mouse em uma citação ou em outro link interno do PDF, como "Figura 3", e um recorte do destino aparece ali mesmo. Clicar continua levando até lá."
  - en: "Link previews: rest the mouse on a citation or another link within the PDF, such as “Figure 3”, and a snippet of its destination appears right there. Clicking still takes you to it."
  - es: "Vista previa de enlaces: deja el ratón sobre una cita u otro enlace interno del PDF, como «Figura 3», y aparece allí mismo un recorte del destino. El clic sigue llevando hasta él."
  - fr: "Aperçu des liens : arrêtez la souris sur une citation ou un autre lien interne du PDF, comme « Figure 3 », et un extrait de sa destination s’affiche sur place. Le clic y mène toujours."
- **Lista de marcações** (`editor/marcacoes.py`):
  - pt: "Lista de marcações: uma aba nova no painel lateral reúne os marca-textos, sublinhados, riscados e comentários do PDF, inclusive os feitos em outros programas. Dá para filtrar por cor ou ver só os que têm comentário, e clicar leva ao trecho."
  - en: "Markup list: a new tab in the side panel gathers the PDF's highlights, underlines, strikethroughs and comments, including those made in other programs. You can filter by color or see only the ones with comments, and clicking takes you to the passage."
  - es: "Lista de marcas: una pestaña nueva en el panel lateral reúne los resaltados, subrayados, tachados y comentarios del PDF, también los hechos en otros programas. Puedes filtrar por color o ver solo los que tienen comentario, y el clic lleva al fragmento."
  - fr: "Liste des annotations : un nouvel onglet du panneau latéral réunit les surlignages, soulignements, textes barrés et commentaires du PDF, y compris ceux d’autres programmes. Vous pouvez filtrer par couleur ou ne voir que ceux avec commentaire, et un clic mène au passage."
- **Favoritos** (`editor/favoritos.py`):
  - pt: "Favoritos: Ctrl+B guarda a página atual em uma lista acima do sumário. Dá para mudar o nome, e eles ficam gravados no PDF. Só o Caramelo mostra essa lista."
  - en: "Bookmarks: Ctrl+B keeps the current page in a list above the table of contents. You can rename bookmarks, and they are saved in the PDF. Only Caramelo shows this list."
  - es: "Marcadores: Ctrl+B guarda la página actual en una lista encima del índice. Puedes cambiarles el nombre, y quedan guardados en el PDF. Solo Caramelo muestra esa lista."
  - fr: "Signets : Ctrl+B garde la page actuelle dans une liste au-dessus du sommaire. Vous pouvez les renommer, et ils sont enregistrés dans le PDF. Seul Caramelo affiche cette liste."
- **Lado a lado** (`editor/janela_lados.py`):
  - pt: "Dois PDFs lado a lado: clique com o botão direito em uma aba e escolha "Abrir lado a lado". As ferramentas agem no lado em que você clicou por último, que tem uma linha caramelo no alto."
  - en: "Two PDFs side by side: right-click a tab and choose “Open side by side”. The tools act on the side you clicked last, which has a caramel line at the top."
  - es: "Dos PDF en paralelo: haz clic derecho en una pestaña y elige «Abrir en paralelo». Las herramientas actúan en el lado en el que hiciste clic por última vez, que tiene una línea caramelo arriba."
  - fr: "Deux PDF côte à côte : faites un clic droit sur un onglet et choisissez « Ouvrir côte à côte ». Les outils agissent sur le côté où vous avez cliqué en dernier, marqué d’une ligne caramel en haut."
- **Mesmo PDF, rolar juntos e arrastar** (`editor/janela_lados.py` e `editor/faixa_abas.py`):
  - pt: "Este PDF nos dois lados: clique com o botão direito na aba para ver duas páginas do mesmo PDF ao mesmo tempo. O que você marca em um lado aparece no outro."
  - pt: "Rolar juntos: clique com o botão direito em uma das abas lado a lado para rolar os dois PDFs ao mesmo tempo."
  - pt: "Arrastar para dividir: arraste uma aba até a borda da página para deixar os PDFs lado a lado ou um em cima do outro."
  - en: "This PDF on both sides: right-click the tab to see two pages of the same PDF at once. What you mark on one side appears on the other."
  - en: "Scroll together: right-click one of the side-by-side tabs to scroll both PDFs at the same time."
  - en: "Drag to split: drag a tab to the edge of the page to place the PDFs side by side or one above the other."
  - es: "Este PDF en los dos lados: haz clic derecho en la pestaña para ver dos páginas del mismo PDF a la vez. Lo que marcas en un lado aparece en el otro."
  - es: "Desplazar juntos: haz clic derecho en una de las pestañas en paralelo para desplazar los dos PDF a la vez."
  - es: "Arrastrar para dividir: arrastra una pestaña hasta el borde de la página para poner los PDF en paralelo o uno encima del otro."
  - fr: "Ce PDF des deux côtés : faites un clic droit sur l’onglet pour afficher deux pages du même PDF à la fois. Ce que vous annotez d’un côté apparaît de l’autre."
  - fr: "Faire défiler ensemble : faites un clic droit sur l’un des onglets côte à côte pour faire défiler les deux PDF en même temps."
  - fr: "Faire glisser pour diviser : faites glisser un onglet jusqu’au bord de la page pour placer les PDF côte à côte ou l’un au-dessus de l’autre."
- **Comparar dois PDFs** (`editor/janela_comparar.py`):
  - pt: "Comparar dois PDFs: no menu do cachorro, escolha a versão de antes e a de depois. O que saiu fica em vermelho, o que entrou, em verde, e uma lista leva a cada diferença. Em Visual, aparecem também mudanças em imagens, desenhos e cores."
  - en: "Compare two PDFs: in the dog menu, choose the version before and the one after. What was removed is in red, what was added is in green, and a list takes you to each difference. Visual also shows changes in images, drawings and colors."
  - es: "Comparar dos PDF: en el menú del perro, elige la versión de antes y la de después. Lo quitado queda en rojo, lo añadido en verde, y una lista te lleva a cada diferencia. En Visual aparecen también los cambios en imágenes, dibujos y colores."
  - fr: "Comparer deux PDF : dans le menu du chien, choisissez la version d’avant et celle d’après. Ce qui a été retiré est en rouge, ce qui a été ajouté en vert, et une liste mène à chaque différence. Visuel montre aussi les changements d’images, de dessins et de couleurs."
- **Modo apresentação** (`editor/apresentar.py`):
  - pt: "Modo apresentação: Shift+F5 mostra o PDF em tela cheia, uma página por vez. Com duas telas, a sua mostra também a próxima página, o tempo, suas anotações e os comentários do PDF. O ponteiro, a caneta e o marca-texto que você usa nela aparecem na tela da plateia. Com uma tela só, leve o mouse ao canto de baixo, à esquerda, para ver os botões."
  - pt: "Anotações da apresentação: escreva o que falar em cada página. Elas ficam gravadas no PDF, e só o Caramelo mostra. Para enviar o arquivo sem elas, use "Cópia sem as anotações da apresentação", no menu Salvar."
  - en: "Presentation mode: Shift+F5 shows the PDF in full screen, one page at a time. With two screens, yours also shows the next page, the time, your notes and the PDF comments. The pointer, pen and highlighter you use on it appear on the audience screen. With a single screen, move the mouse to the bottom left corner to see the buttons."
  - en: "Presentation notes: write what to say on each page. They are saved in the PDF, and only Caramelo shows them. To send the file without them, use “Copy without the presentation notes” in the Save menu."
  - es: "Modo presentación: Mayús+F5 muestra el PDF en pantalla completa, una página a la vez. Con dos pantallas, la tuya muestra también la página siguiente, el tiempo, tus notas y los comentarios del PDF. El puntero, el bolígrafo y el resaltador que usas en ella aparecen en la pantalla del público. Con una sola pantalla, lleva el ratón a la esquina inferior izquierda para ver los botones."
  - es: "Notas de la presentación: escribe qué decir en cada página. Quedan guardadas en el PDF, y solo Caramelo las muestra. Para enviar el archivo sin ellas, usa «Copia sin las notas de la presentación», en el menú Guardar."
  - fr: "Mode présentation : Maj+F5 affiche le PDF en plein écran, une page à la fois. Avec deux écrans, le vôtre affiche aussi la page suivante, la durée, vos notes et les commentaires du PDF. Le pointeur, le stylo et le surligneur que vous y utilisez apparaissent sur l’écran du public. Avec un seul écran, amenez la souris dans le coin inférieur gauche pour voir les boutons."
  - fr: "Notes de présentation : écrivez que dire sur chaque page. Elles sont enregistrées dans le PDF, et seul Caramelo les affiche. Pour envoyer le fichier sans elles, utilisez « Copie sans les notes de présentation » dans le menu Enregistrer."
- **Funções extras** (`editor/extras.py` e `empacotar/extras.iss`):
  - pt: "Funções extras: retirar o fundo de fotos e escolher um elemento da imagem usam arquivos grandes, que agora podem ser baixados já na instalação. No menu do cachorro, "Funções extras" mostra quanto cada uma ocupa e permite baixar ou remover."
  - en: "Extra features: removing the background from photos and selecting an object in an image use large files, which can now be downloaded during installation. In the dog menu, “Extra features” shows how much space each one takes and lets you download or remove it."
  - es: "Funciones extra: quitar el fondo de las fotos y elegir un elemento de la imagen usan archivos grandes, que ahora se pueden descargar durante la instalación. En el menú del perro, «Funciones extra» muestra cuánto ocupa cada una y permite descargarla o quitarla."
  - fr: "Fonctions supplémentaires : retirer le fond des photos et choisir un élément de l’image utilisent de gros fichiers, qui peuvent maintenant être téléchargés dès l’installation. Dans le menu du chien, « Fonctions supplémentaires » indique la place occupée par chacune et permet de la télécharger ou de la supprimer."
- **PDF/A e PDF/X** (`editor/formatos.py`):
  - pt: "PDF/A e PDF/X: no menu Salvar, gere uma cópia no formato pedido para arquivar, protocolar ou enviar à gráfica. Antes de salvar, o Caramelo mostra o que mudou nela. Na primeira vez, ele baixa 65 MB."
  - en: "PDF/A and PDF/X: in the Save menu, create a copy in the format required for archiving, filing or sending to a print shop. Before saving, Caramelo shows what changed in it. The first time, it downloads 65 MB."
  - es: "PDF/A y PDF/X: en el menú Guardar, genera una copia en el formato pedido para archivar, presentar o enviar a la imprenta. Antes de guardar, Caramelo muestra qué cambió en ella. La primera vez, descarga 65 MB."
  - fr: "PDF/A et PDF/X : dans le menu Enregistrer, créez une copie dans le format demandé pour archiver, déposer ou envoyer à l’imprimeur. Avant l’enregistrement, Caramelo montre ce qui a changé. La première fois, il télécharge 65 Mo."
- **Extrair imagens** (`editor/extrair.py`):
  - pt: "Extrair imagens: escolha em miniaturas quais imagens do PDF salvar. Cada uma sai no tamanho em que está guardada no arquivo."
  - en: "Extract images: choose from thumbnails which images in the PDF to save. Each one comes out at the size stored in the file."
  - es: "Extraer imágenes: elige en miniaturas qué imágenes del PDF guardar. Cada una sale con el tamaño guardado en el archivo."
  - fr: "Extraire les images : choisissez parmi les miniatures les images du PDF à enregistrer. Chacune est extraite à la taille enregistrée dans le fichier."
- **Cortar margens e mudar o tamanho** (`editor/janela_medidas.py`):
  - pt: "Cortar margens e mudar o tamanho: no menu Páginas, esconda as margens ou deixe todas as páginas no mesmo tamanho. A margem cortada continua no arquivo e pode voltar."
  - en: "Crop margins and resize: in the Pages menu, hide the margins or make every page the same size. The cropped margin stays in the file and can be shown again."
  - es: "Recortar márgenes y cambiar el tamaño: en el menú Páginas, oculta los márgenes o deja todas las páginas del mismo tamaño. El margen recortado sigue en el archivo y puede volver."
  - fr: "Rogner les marges et changer la taille : dans le menu Pages, masquez les marges ou donnez la même taille à toutes les pages. La marge rognée reste dans le fichier et peut réapparaître."
- **Páginas vazias ou repetidas** (`editor/repetidas.py`):
  - pt: "Páginas vazias ou repetidas: no menu Páginas, o Caramelo procura e mostra as que achou. Só saem as que você deixar marcadas."
  - en: "Blank or repeated pages: in the Pages menu, Caramelo looks for them and shows what it found. Only the ones you leave selected are deleted."
  - es: "Páginas vacías o repetidas: en el menú Páginas, Caramelo las busca y muestra las que encontró. Solo salen las que dejes marcadas."
  - fr: "Pages vides ou répétées : dans le menu Pages, Caramelo les recherche et montre celles qu’il a trouvées. Seules celles que vous laissez cochées sont supprimées."
- **Achatar** (`editor/copias.py`):
  - pt: "Achatar: gere uma cópia em que as marcações e os campos fazem parte da página e não podem mais ser movidos nem apagados com um clique."
  - en: "Flatten: create a copy in which markup and form fields are part of the page and can no longer be moved or deleted with a click."
  - es: "Acoplar: genera una copia en la que las marcas y los campos forman parte de la página y ya no se pueden mover ni borrar con un clic."
  - fr: "Aplatir : créez une copie où les annotations et les champs font partie de la page et ne peuvent plus être déplacés ni effacés d’un clic."
- **Reparar** (`editor/reparar.py`):
  - pt: "Reparar: se um PDF estiver danificado, o Caramelo tenta recuperar as páginas em uma cópia e diz quantas conseguiu."
  - en: "Repair: if a PDF is damaged, Caramelo tries to recover its pages in a copy and tells you how many it got back."
  - es: "Reparar: si un PDF está dañado, Caramelo intenta recuperar las páginas en una copia y dice cuántas consiguió."
  - fr: "Réparer : si un PDF est endommagé, Caramelo tente de récupérer les pages dans une copie et indique combien il en a retrouvé."
- **Dados do arquivo** (`editor/dados.py`):
  - pt: "Dados do arquivo: veja e mude o título, o autor, o assunto e as palavras-chave gravados no PDF."
  - en: "File properties: view and change the title, author, subject and keywords stored in the PDF."
  - es: "Datos del archivo: consulta y cambia el título, el autor, el asunto y las palabras clave grabados en el PDF."
  - fr: "Propriétés du fichier : consultez et modifiez le titre, l’auteur, le sujet et les mots-clés enregistrés dans le PDF."
- **Pôster** (`editor/impressao.py`):
  - pt: "Imprimir em pôster: em Disposição, na janela de impressão, divida uma página em várias folhas. Riscos nas pontas mostram onde colar."
  - en: "Poster printing: under Layout in the print window, split a page across several sheets. Marks at the ends show where to glue them."
  - es: "Imprimir en póster: en Disposición, en la ventana de impresión, divide una página en varias hojas. Las marcas de los extremos muestran dónde pegarlas."
  - fr: "Imprimer en affiche : sous Disposition, dans la fenêtre d’impression, répartissez une page sur plusieurs feuilles. Des repères aux extrémités montrent où les coller."
- As abas do painel lateral agora são ícones, e só a aberta mostra o nome.
- Correção: links em páginas giradas podiam ficar fora do lugar depois de reconhecer o texto.
- Correção: alguns PDFs incompletos mostravam "Algo deu errado"; agora o app diz que o arquivo está danificado e oferece reparar.
- Correção: com a página ajustada à largura, uma barra de rolagem horizontal aparecia sem necessidade em alguns tamanhos de janela.
- Correção: imprimir, exportar sem as marcações e reconhecer o texto podiam falhar em páginas com comentários ou marcas feitos em outros programas.
- Correção: em Imagens para PDF, a última imagem podia ficar fora do PDF se "Criar PDF" fosse clicado no instante em que a leitura terminava.
- **Botão direito no Explorador** (`empacotar/menu.iss`, `empacotar/menu/Menu.cs`, `editor/pedidos.py` e `editor/juntar.py`):
  - pt: "Botão direito no Explorador: em um PDF, o item "Caramelo" junta, compacta, converte em imagens, extrai as imagens e salva em PDF/A ou PDF/X. Escolha vários PDFs e imagens para fazer um PDF só, na ordem que você quiser. No Windows 11, o item fica em "Mostrar mais opções"."
  - en: "Right-click in File Explorer: on a PDF, the “Caramelo” item merges, compresses, converts to images, extracts images and saves as PDF/A or PDF/X. Select several PDFs and images to make a single PDF, in the order you want. On Windows 11, the item is under “Show more options”."
  - es: "Clic derecho en el Explorador: en un PDF, el elemento «Caramelo» une, comprime, convierte en imágenes, extrae las imágenes y guarda en PDF/A o PDF/X. Selecciona varios PDF e imágenes para hacer un solo PDF, en el orden que quieras. En Windows 11, el elemento está en «Mostrar más opciones»."
  - fr: "Clic droit dans l’Explorateur : sur un PDF, l’élément « Caramelo » fusionne, compresse, convertit en images, extrait les images et enregistre en PDF/A ou PDF/X. Sélectionnez plusieurs PDF et images pour obtenir un seul PDF, dans l’ordre de votre choix. Sous Windows 11, l’élément se trouve dans « Afficher plus d’options »."

- **Digitalizar** (`editor/digitalizar.py`, `editor/aparelhos.py` e `editor/folha.py`), no menu do cachorro e em "Converter", na tela inicial:
  - **De onde vêm as páginas:** a janela abre com três botões, Galeria de fotos, Câmera e Scanner. Depois da escolha, eles ficam no alto da coluna direita, e dá para juntar no mesmo PDF páginas de origens diferentes. Os nomes dos aparelhos só aparecem dentro de cada botão.
  - **Galeria de fotos:** fotos que já existem, no celular vinculado ou no computador, escolhidas ou arrastadas para a janela.
  - **Scanner:** os que o Windows reconhece como scanner. Vidro ou alimentador, frente e verso, cores e resolução, conforme o que o aparelho aceita. Se o papel atolar, as folhas já digitalizadas ficam. As opções escolhidas continuam ao ir a outra origem e voltar.
  - **Câmera do celular:** Android vinculado ao Windows 11 e mostrado no Explorador. A foto tirada depois de escolher Câmera entra sozinha, em qualidade total; as antigas ficam na Galeria. Sem celular vinculado, a janela explica como vincular (e, no iPhone, a passar as fotos para o computador) e já mostra as webcams. Se o celular não responde, ela diz o que conferir e abre a lista de webcams. O app só lê a pasta do celular.
  - **Câmera ao vivo:** as webcams, em uma lista recolhida ("Câmeras do computador"), ou o celular, em "Ver a câmera do celular ao vivo". Só liga pelo botão e desliga ao trocar de origem, criar o PDF ou fechar. O A55 envia 1280 × 720, pouco para reconhecer letras comuns, e a janela avisa.
  - **A folha na foto:** o app acha os quatro cantos, endireita, dá o tamanho do papel (A4, Carta ou Ofício, pela proporção) e clareia o fundo. Os cantos podem ser arrastados, também pelo teclado. A aparência pode ser papel branco, tons de cinza ou como na foto. Sem contorno, a foto entra inteira, na proporção dela.
  - **PDF:** abre em uma aba nova, por salvar. O texto é reconhecido ali, se a caixa estiver marcada.
  - A localização e os outros dados gravados na foto não vão para o PDF.
  - Tudo é feito no computador. As cópias das fotos ficam na pasta de trabalho e saem ao fechar a janela; se o app cair, a abertura seguinte as apaga.

Todos os itens da 1.4.0 estão construídos. Falta conferir à mão e lançar.

Depois da 1.4.0:

- **Linux:** antes da 2.0. O mesmo programa, com as partes do Windows refeitas.
- **2.0:** escrita com caneta, com pressão, traço que vira forma, borracha parcial, páginas prontas para escrever e cor do papel.

### Miniaturas no Windows

- **Miniaturas dos PDFs no Windows** (1.2.0):
  - A primeira página com o cachorro em 57% do lado. Sem ela (senha, arquivo estragado, mais de 200 MB, mais de 10 segundos ou tamanho pequeno), aparece `editor/documento.ico`, desenhado por `empacotar/icones.py`.
  - O componente é `empacotar/miniaturas/Miniaturas.cs`, compilado por `gerar.py` com o que já vem no Windows. Usa o leitor de PDF do Windows, em um processo separado, porque ele derruba o processo ao encerrar.
  - Fica em `miniaturas`, na pasta do programa, com nome próprio a cada mudança: a atualização não precisa trocar um arquivo em uso.
  - Sempre ligada, sem opção de desligar (decisão de 25/12/2026).
  - A página é desenhada grande e depois reduzida: direto no tamanho da miniatura, o leitor do Windows borra as letras pequenas.

### Funções extras

- **Regra** (`decisoes/005-basico-e-extras.md`): extra é só o que precisa de um arquivo grande à parte. `EXTRAS`, em `editor/extras.py`, é a lista única, com o endereço, o tamanho e o SHA-256 em `editor/recorte.py`. Um extra novo entra ali e aparece no app e no instalador.
- **No app:** "Funções extras", no menu do Caramelo, mostra o que cada uma faz e quanto ocupa, baixa e remove. O aviso no primeiro uso continua.
- **No instalador comum:** uma página com uma caixa para cada extra que falta, desmarcada. Ela não aparece ao atualizar pelo app nem quando está tudo instalado. O download vem antes de copiar o programa; se falhar ou for cancelado, a instalação termina sem ele.
- **Instalação silenciosa** (winget): não baixa extras, a não ser com `/EXTRAS=fundo,elemento,formatos`.
- **Onde ficam:** os baixados, em `%LOCALAPPDATA%\Caramelo\modelos`; os do instalador completo, em `modelos`, na pasta do programa. O app procura nos dois lugares.

### Janela de atualização ao abrir

- **Desde a 1.3.0:** quando a consulta do dia acha uma versão nova, abre a `DialogoAtualizar`, com o que mudou, "Agora não" e o botão de baixar.
  - Uma vez a cada abertura do app, uns 5 segundos depois de tudo aparecer. Espera se há outra janela ou menu aberto, texto sendo escrito, tela cheia ou janela minimizada.
  - "Não mostrar de novo" vale só para aquela versão (`versao_dispensada`, nas configurações). O botão "Atualizar" continua no alto, e a versão seguinte volta a avisar.
  - Não abre com a consulta desligada, quando ela falha ou quando a própria pessoa buscou em "Sobre o Caramelo".
  - Aberta sozinha, nenhum botão começa como principal nem com o foco: o Enter e a barra de espaço de quem digitava não iniciam a atualização nem fecham a janela.

### Enter nas janelas

- **Desde a 1.3.2:** o Enter aciona o botão em foco. Com o foco em um campo, aciona o botão principal. Vem de `Dialogo`, em `editor/pecas.py`: toda janela nova com botões deve partir dela.

### Marca-texto

- Desde a 1.3.0, os textos dizem "marca-texto" e "marcar". O nome interno continua `grifo`: abas guardadas e PDFs já salvos dependem dele.

## Fontes

- Área da assinatura gov.br: https://www.ufrgs.br/ppgav/wp-content/uploads/2026/07/GUIA-ASSINATURA-ELETRONICA.pdf
- Remoção de fundo: https://github.com/danielgatis/rembg
- Licença do PyMuPDF: https://pymupdf.readthedocs.io/en/latest/about.html
