<p align="center"><img src="editor/marca/caramelo.svg" width="96" alt="Cachorro caramelo, símbolo do app"></p>

# Caramelo

**[Read this in English](README.en.md)** · Site em [English](https://pdfcaramelo.com.br/en/), [español](https://pdfcaramelo.com.br/es/) e [français](https://pdfcaramelo.com.br/fr/)

Leitor e editor de PDF para Windows, gratuito e de código aberto, em português, inglês, espanhol e francês. Feito para ler e marcar livros, estudar artigos e resolver o dia a dia com PDFs, sem enviar seus documentos para a internet.

**[Baixar para Windows](https://github.com/lucasgs160/caramelo/releases/latest)** · [Site do Caramelo](https://pdfcaramelo.com.br/) · grátis, sem conta e sem anúncio

![Um texto com trechos marcados, no modo claro](imagens/tela_clara.png)

## O que ele faz

- **Ler e estudar:** abas que voltam onde você parou, busca que ignora acentos, sumário, tela cheia e modo escuro.
- **Marcar:** usar o marca-texto, sublinhar, riscar, desenhar e comentar.
- **Editar:** textos, imagens e formas sobre a página; inserir, girar, reordenar, juntar, dividir, cortar e redimensionar páginas.
- **Formulários:** preencher, e também criar os campos.
- **Páginas escaneadas:** reconhece o texto com o OCR do Windows, para buscar, copiar e marcar.
- **Anonimizar:** apaga o conteúdo do arquivo salvo, em vez de só cobrir.
- **Imagens:** recortar, tirar o fundo e isolar um elemento.
- **Idiomas:** português, inglês, espanhol e francês. Segue o do Windows, e dá para trocar no menu do Caramelo.
- **Converter:** imagens para PDF, PDF para imagens, extrair as imagens de um PDF e salvar em PDF/A ou PDF/X.
- **E mais:** senha, compactação, numeração, marca-d'água, dados do arquivo, cópia achatada, reparo de PDF danificado, comparação de dois PDFs, digitalização por scanner, fotos do celular ou câmera, itens no botão direito do Explorador e impressão com prévia, em livreto ou em pôster.

O Caramelo não altera o texto que já existe no PDF nem faz assinatura digital: ele reserva o espaço para você assinar no gov.br.

![O mesmo texto no modo escuro](imagens/tela_escura.png)

## Instalar

Precisa do Windows 10 (versão 1809 ou mais nova) ou 11, de 64 bits. Não pede administrador.

1. Na [página de versões](https://github.com/lucasgs160/caramelo/releases/latest), em *Assets*, baixe um dos instaladores:
   - **Caramelo-(versão).exe**: menor, indicado para a maioria. As funções extras, que retiram o fundo de fotos (179 MB), isolam um elemento da imagem (37 MB) e salvam em PDF/A e PDF/X (65 MB), são baixadas só se você marcar na instalação ou aceitar no app.
   - **Caramelo-(versão)-completo.exe**: já traz as duas funções extras de imagem, para usar sem internet. A de PDF/A e PDF/X é baixada no primeiro uso.
2. Abra o arquivo e siga as telas.

**Pelo winget:** se preferir, abra o PowerShell e rode:

```powershell
winget install LucasGalvaoSantos.Caramelo
```

O winget pode trazer uma versão anterior. Nesse caso, o Caramelo avisa e se atualiza com um clique.

**O Windows mostrou um alerta?** O instalador ainda não tem assinatura digital, então pode aparecer "O Windows protegeu o computador". Continue só se você baixou o arquivo da página oficial do projeto: clique em **Mais informações** e em **Executar assim mesmo**.

**Versões novas:** o app avisa com um botão **Atualizar**, no alto da janela. Nada é instalado sem o seu clique, e cada atualização é conferida por uma assinatura antes de ser aberta. O que mudou está em [Novidades](NOVIDADES.md).

## Privacidade

- Seus documentos ficam no seu computador. Não há conta, anúncio nem coleta de dados de uso.
- O app só acessa a internet para duas coisas: ver, uma vez por dia, se há versão nova, e baixar as funções extras, depois que você aceita. O instalador só as baixa se você marcar. A consulta não envia nada seu e pode ser desligada em **Sobre o Caramelo**. Clicar em um link do PDF abre o seu navegador.
- As abas abertas ficam guardadas em `%LOCALAPPDATA%\Caramelo`, com as edições, até você fechá-las. Ao desinstalar, o app pergunta se deve apagar esses dados.
- Quando o Caramelo é o leitor padrão, o Windows mostra a primeira página dos PDFs e guarda essa imagem no seu computador. PDF com senha não ganha miniatura.

## Política de assinatura (Code signing policy)

O instalador ainda não tem uma assinatura que o Windows reconheça. Quem aprova as versões e o que pode ser assinado está na [política de assinatura](https://pdfcaramelo.com.br/assinatura/) (*code signing policy*, also in English).

## Rodar pelo código

Com o Python 3.14 no Windows:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requisitos-dev.txt
.venv\Scripts\python.exe -m editor
```

Para testar:

```powershell
.venv\Scripts\python.exe -m pytest testes
```

Para gerar o programa e o instalador, com o [Inno Setup 6](https://jrsoftware.org/isdl.php) instalado:

```powershell
.venv\Scripts\python.exe empacotar\gerar.py
.venv\Scripts\python.exe empacotar\provar.py build\Caramelo\Caramelo.exe
```

Os textos do app são escritos em português, dentro de `tr()`, e traduzidos em `editor/idiomas`; `testes/test_idiomas.py` acusa o que falta. As decisões do projeto estão na [especificação](ESPECIFICACAO.md).

## Ajudar

Sugestões e avisos de erro são bem-vindos na área de *Issues*. Conte a versão, que aparece no fim do menu do Caramelo, e o que você fez antes do erro. Não envie PDFs com dados pessoais.

Falhas de segurança têm [um caminho próprio](SECURITY.md).

## Licença

© 2026 Lucas Galvão Santos. O código está sob a [GNU AGPL 3](LICENSE): você pode usar, copiar, modificar e redistribuir, e quem distribuir uma versão modificada precisa oferecer o código dela sob a mesma licença. O Caramelo é oferecido sem nenhuma garantia.

O nome Caramelo e o desenho do cachorro são [reservados](MARCA.md).

O app usa, entre outros, [PyMuPDF](https://github.com/pymupdf/PyMuPDF) (AGPL 3), [Qt e PySide6](https://www.qt.io/) (LGPL 3), [ONNX Runtime](https://onnxruntime.ai/) (MIT) e os modelos ISNet e MobileSAM (Apache 2.0), obtidos do projeto [rembg](https://github.com/danielgatis/rembg). Para PDF/A e PDF/X, baixa o [Ghostscript](https://www.ghostscript.com/) (AGPL 3).
