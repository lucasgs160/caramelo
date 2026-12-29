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
- Desfazer e refazer.
- Modo escuro na interface. **(proposta)** Opção separada para escurecer também a página, sem afetar impressão nem arquivo salvo.
- Funcionamento 100% offline, incluindo OCR e edição de imagem.

### PDFs grandes (livros acadêmicos)
- Só as páginas visíveis e as vizinhas são desenhadas. As demais carregam conforme a rolagem.
- Miniaturas e busca rodam em segundo plano, sem travar a leitura.
- A lista da busca mostra o trecho em volta de cada resultado.
- Tela cheia (F11): só a página e as opções da ferramenta. Esc ou F11 sai.
- A janela cabe em metade de uma tela de 1366 pontos; o que não cabe na barra vai para o menu "mais".
- A barra de ferramentas tem 39 pontos de altura e a de opções, 30. O painel lateral começa recolhido em cada abertura; F4 ou o primeiro botão da barra o mostra. A menor largura dele é a que mostra inteiros os nomes das três abas, em qualquer idioma.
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

A remoção de fundo e o recorte automático usam modelos que rodam no computador. Eles ficam na pasta `modelos` (cerca de 215 MB). No programa instalado, são baixados no primeiro uso, com aviso do tamanho. A cada carga, o app confere se o arquivo é igual ao original; se não for, oferece baixar de novo. Cabelo, transparência e fundo parecido com o objeto podem exigir correção manual.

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
- São apagados: letras, pixels, desenhos, comentários, campos e links sob a área; texto oculto e alternativo; títulos do sumário com o trecho apagado; versões antigas de imagens; e, se a pessoa quiser, autor, título e outros dados.
- Depois de salvar, a cópia de trabalho e o desfazer também são substituídos.
- Se um desenho em curvas ou o texto não puder ser apagado só em parte, a página vira imagem, com o texto restante pesquisável. Desde a 1.3.1, isso é raro ao apagar um nome repetido, e o app não trata mais essa página como escaneada. PDFs salvos assim até a 1.3.0 continuam com a oferta de reconhecer o texto.
- O app relê as páginas antes de gravar. Se sobrar texto sob uma área, o salvamento é cancelado.
- Limites: anexos do PDF não são alterados, e o app não reconhece sozinho o que é dado pessoal.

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
- **Converter** (pronto): o botão da tela inicial reúne as duas conversões, que também estão no menu do Caramelo.
  - **PDF para imagens:** PNG ou JPG, de todas as páginas, da atual ou de um intervalo. Sem PDF aberto, o app pede o arquivo e não abre uma aba para ele.
  - **Imagens para PDF:** uma imagem por página, com miniaturas para mudar a ordem, girar e retirar. O PDF abre em uma aba nova, ainda não salvo.
    - Tamanho "Igual ao da imagem": a página tem a proporção exata da imagem, sem margem. O lado maior vai até 29,7 cm; a imagem de scanner, que informa a resolução, mantém o tamanho real. As resoluções de captura de tela (96, 144, 192, 216 e 288 pontos por polegada) e as acima de 9600, de microscópio, não contam.
    - A4, Carta (21,6 × 27,9 cm) e Ofício (21,6 × 35,6 cm): em pé ou deitada conforme a imagem, com margem de 1 cm, que pode ser trocada.
    - O JPEG entra como está, sem perder qualidade, só sem local, data, câmera e outros dados. As outras imagens entram sem perda. O fundo transparente fica branco.
    - Um TIFF com várias páginas vira várias páginas; se o arquivo estiver cortado, o aviso diz que faltaram. De uma imagem animada, entra só o primeiro quadro.
    - Uma imagem que não abre não impede as outras, e o aviso diz o nome dela. HEIC, o formato do iPhone, não é lido.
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
- Instalado, o app guarda abas e configurações em `%LOCALAPPDATA%\Caramelo`. Atualizar ou desinstalar não apaga isso sem perguntar.

## 11. Pendências

1. Confirmar a medida do selo em um PDF realmente assinado pelo gov.br. Não impede a construção.

### Próxima versão

Nada pronto e ainda não lançado.

### Miniaturas no Windows

- **Miniaturas dos PDFs no Windows** (1.2.0):
  - A primeira página com o cachorro em 57% do lado. Sem ela (senha, arquivo estragado, mais de 200 MB, mais de 10 segundos ou tamanho pequeno), aparece `editor/documento.ico`, desenhado por `empacotar/icones.py`.
  - O componente é `empacotar/miniaturas/Miniaturas.cs`, compilado por `gerar.py` com o que já vem no Windows. Usa o leitor de PDF do Windows, em um processo separado, porque ele derruba o processo ao encerrar.
  - Fica em `miniaturas`, na pasta do programa, com nome próprio a cada mudança: a atualização não precisa trocar um arquivo em uso.
  - Sempre ligada, sem opção de desligar (decisão de 25/12/2026).
  - A página é desenhada grande e depois reduzida: direto no tamanho da miniatura, o leitor do Windows borra as letras pequenas.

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
