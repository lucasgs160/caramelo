# Textos do site

24/12/2026. Primeira versão dos textos, pela voz do guia da marca: direta, honesta, acolhedora e calma.
Para ver os textos no lugar, rode `site\gerar.py --rascunho` e abra `build/site/index.html`. Trechos entre `{ }` são preenchidos sozinhos a partir da versão publicada.

**Para quem:** alguém que procura um leitor de PDF para estudar ou trabalhar, não conhece o Caramelo e tem motivo para desconfiar de programa grátis.

**O que precisa ficar na cabeça:**

1. É grátis: sem assinatura nem planos premium.
2. Feito para ler e marcar.
3. Tem as funções do dia a dia: marca-texto, anonimização, páginas e imagens.
4. Os documentos ficam no seu computador.

---

## Início · `/`

**Título na busca (54 letras):** Caramelo: leitor e editor de PDF grátis para o Windows
**Descrição na busca:** Leia, marque e edite PDFs em português, sem mensalidade, conta ou anúncio. Seus documentos ficam no seu computador. Para Windows 10 e 11.

### 1. Topo

Novidades · Ajuda · Privacidade · Código

### 2. Abertura

# Leia, ==marque== e edite. Seus PDFs sem assinatura ou planos premium.

O Caramelo é um leitor e editor de PDF para Windows, gratuito e em português.

**[ Baixar para Windows ]**
Versão {1.1.0}, {55 MB}. Windows 10 ou 11, de 64 bits.

*No celular:* **[ Enviar para o computador ]** O Caramelo roda no Windows. Abra pdfcaramelo.com.br no seu computador.

*Imagem:* o app com um texto marcado e o cachorro apoiado na janela.
*Texto alternativo:* O Caramelo aberto em um texto com trechos marcados em amarelo e azul.

### 3. Marcar e continuar

## Feito para ler com o marca-texto na mão

**Continue de onde parou.** Depois de fechar, o Caramelo abre os mesmos PDFs e páginas em que você estava antes.

*Folha para experimentar:*
Cinco cores à mão. Escolha uma e selecione este texto: ==é assim que o marca-texto fica==.

### 4. Funcionalidades

## Funcionalidades

| Nome | Frase |
|---|---|
| **Marca-texto** | Selecione o texto e marque em uma de cinco cores. Em imagens e páginas escaneadas, marque à mão livre. |
| **Anonimização** | Apaga nomes, números e trechos do arquivo salvo, em vez de só cobrir. Confira antes de enviar. |
| **Ordem das páginas** | Arraste as páginas para mudar a ordem. Também dá para girar, excluir, juntar e dividir. |
| **Editor de imagens** | Recorte, ajuste e corrija com o pincel antes de pôr a imagem na página. |
| **Tirar o fundo** | Um clique separa o elemento principal do que está atrás. |
| **Selecionar objeto** | Clique no que você quer manter, e o resto sai. Dá para escolher mais de um. |
| **Busca** | Digite "memoria" e encontre também "memória". |
| **Comentários** | Comente, sublinhe, risque e desenhe sobre a página. |
| **Formulários** | Preencha, mesmo quando o PDF não tem campos, ou crie os seus. |
| **Páginas escaneadas** | Reconhece o texto, para você buscar, copiar e marcar. |
| **Modo escuro** | Muda o app e, se você quiser, a página também. |
| **Senha e tamanho** | Proteja com senha ou gere uma cópia mais leve. |
| **Espaço para assinar** | Reserva o lugar do selo do gov.br, com nome e CPF. |
| **Impressão** | Veja antes de imprimir, com ou sem as marcações. |

### 5. Privacidade

## Seus documentos ficam no seu computador

- Não tem conta nem anúncio.
- Não coleta dados de uso.
- Só muda o arquivo original quando você manda salvar.
- Usa a internet para duas coisas: ver se há versão nova e baixar os modelos de imagem, se você aceitar.

Link: Ver a privacidade em detalhes

### 6. Limites

## O que ele não faz

- **Mudar o texto que já está no PDF.** Dá para escrever por cima, mas não reescrever a frase original.
- **Assinar digitalmente.** Ele prepara o espaço; a assinatura é feita no gov.br.
- **Rodar no Mac, no Linux ou no celular.** Só no Windows.

### 7. Baixar

## Baixe o Caramelo

Gratuito, sem versão paga e de código aberto. Não pede administrador para instalar.

**[ Baixar para Windows ]**
Versão {1.1.0}, {55 MB}. Windows 10 ou 11, de 64 bits.

*No celular:* **[ Enviar para o computador ]**, sem o link da versão completa.

Links: Baixar a versão completa, com os modelos de imagem ({244 MB}) · O Windows mostrou um alerta?

### 8. Rodapé

© 2026 Lucas Galvão Santos. Código sob a AGPL 3. O nome e o cachorro são reservados.
No alto, ao lado do menu, a escolha do idioma: Português · English · Español · Français. Leva à mesma página.
Código · Avisar um erro · Segurança · Licença · Política de assinatura (Code signing policy)

---

## Ajuda · `/ajuda/`

**Título na busca:** Ajuda: instalar e usar o Caramelo
**Descrição na busca:** Como instalar o Caramelo, o que fazer se o Windows mostrar um alerta e respostas para as dúvidas mais comuns.

# Ajuda

Instalar, entender o alerta do Windows e tirar dúvidas.

*Imagem:* o cachorro lendo.

## Instalar

1. **Baixe o instalador.** Use só este site ou a página do projeto no GitHub.
2. **Abra o arquivo.** Ele não pede administrador.
3. **Siga as telas.** No fim, você pode escolher o Caramelo como leitor padrão de PDF.

## O Windows mostrou um alerta?

É esperado. O instalador ainda não tem assinatura digital, e o Windows avisa quando não reconhece quem fez um programa.

> **Continue só se você baixou daqui ou do GitHub do projeto**
> Se o arquivo veio de outro lugar, apague e baixe de novo.

1. **Clique em "Mais informações".** Fica na tela "O Windows protegeu o computador".
2. **Clique em "Executar assim mesmo".** A instalação começa.

**Se não aparecer essa opção:** o Controle Inteligente de Aplicativos do Windows 11 pode estar bloqueando o app. Não recomendamos desligar essa proteção só para instalar o Caramelo.

## Conferir o arquivo

Opcional. Serve para saber se o arquivo chegou inteiro. No PowerShell, rode o comando e compare o resultado com o código abaixo.

`Get-FileHash "$HOME\Downloads\Caramelo-{1.1.0}.exe"`

SHA-256 da versão {1.1.0}: `{código}`

## Perguntas

**É grátis mesmo?**
Sim. Não há versão paga, conta nem anúncio. O código é aberto, e qualquer pessoa pode ver como o app funciona.

**Qual versão devo baixar?**
A comum serve para quase todo mundo. A completa já traz os modelos que tiram o fundo de fotos e isolam um elemento. Na comum, eles são baixados só se você usar essas funções, e somam 215 MB.

**Funciona sem internet?**
Sim, para ler, marcar, editar e salvar. A internet só é usada para ver se há versão nova e para baixar os modelos de imagem.

**O arquivo original muda sozinho?**
Não. Suas edições ficam guardadas no app, e o PDF só muda quando você manda salvar.

**Por que não consigo mudar uma frase do PDF?**
O Caramelo não altera o texto que já existe. Você pode pôr uma caixa de texto por cima.

**Posso assinar um documento?**
O Caramelo cria a linha com nome e CPF e reserva o espaço do selo. A assinatura é feita depois, no site do gov.br.

**O texto reconhecido saiu com erros. Por quê?**
O reconhecimento é o do próprio Windows. Letras apagadas atrapalham, e os números sempre merecem conferência. Se o Windows não tiver o português instalado, o Caramelo avisa.

**Como deixo o Caramelo como leitor padrão?**
Nas Configurações do Windows, abra Aplicativos, depois Aplicativos padrão, e procure por .pdf.

**Em que idiomas ele funciona?**
Português, inglês, espanhol e francês. O Caramelo segue o idioma do Windows, e você pode trocar em Idioma, no menu do Caramelo.

**Como desinstalo?**
Nas Configurações do Windows, em Aplicativos. O Caramelo pergunta se deve apagar também as abas e as configurações.

## Avisar um erro

Conte a versão, que aparece no fim do menu do Caramelo, e o que você fez antes do erro. Não envie PDFs com dados pessoais.

**[ Avisar no GitHub ]**
Não tem conta no GitHub? Escreva para {e-mail do projeto}.
Achou uma falha de segurança? Use o caminho reservado.

---

## Novidades · `/novidades/`

**Título na busca:** Novidades do Caramelo
**Descrição na busca:** O que mudou em cada versão do Caramelo, leitor e editor de PDF para Windows.

# Novidades

O app avisa quando sai uma versão nova. Nada é instalado sem o seu clique.

*O resto da página vem de [NOVIDADES.md](../NOVIDADES.md), da versão mais nova para a mais antiga.*

---

## Privacidade · `/privacidade/`

**Título na busca:** Privacidade no Caramelo
**Descrição na busca:** O que o app e o site do Caramelo fazem, e não fazem, com os seus dados.

# Privacidade

Seus documentos ficam no seu computador. Esta página explica o resto.

## No app

- **Documentos:** o Caramelo não envia seus PDFs a ninguém.
- **Uso:** ele não coleta dados de uso e não tem conta nem anúncio.
- **Abas abertas:** ficam guardadas no seu computador, sem criptografia, com o conteúdo dos documentos. Fechar a aba apaga essa cópia.
- **Arquivos recentes:** a tela inicial guarda a lista e uma miniatura da primeira página, até você escolher "Limpar recentes". PDF com senha não ganha miniatura.
- **Miniaturas nas pastas:** quando o Caramelo é o leitor padrão, o Windows mostra a primeira página dos PDFs e guarda essa imagem no seu computador. PDF com senha não ganha miniatura.
- **Links:** clicar em um link do PDF abre o seu navegador.

## Quando o app usa a internet

| Quando | Para quê | Como evitar |
|---|---|---|
| Uma vez por dia | Ver se há versão nova | Desligue em "Sobre o Caramelo" |
| Quando você aceita | Baixar uma atualização | Não clique em Atualizar |
| Quando você aceita | Baixar os modelos de imagem | Use a versão completa |

Nesses momentos, o GitHub, que guarda os arquivos, vê o endereço IP da conexão, como todo site que você visita. O app não informa a sua versão nem o seu computador.

## Neste site

- **Sem cookies** e sem contador de visitas.
- **Sem formulários:** o site não pede nenhum dado seu.
- **Nada de terceiros:** letras e imagens vêm daqui mesmo.
- **Endereço IP:** o site fica no GitHub, que registra o IP das visitas por segurança. Veja a política de privacidade do GitHub.

## Se você escrever para o projeto

O que você publica no GitHub fica visível para todos. O e-mail chega só à caixa do projeto, que fica no Gmail. Nos dois casos, não envie PDFs nem dados pessoais.

---

## Política de assinatura · `/assinatura/`

**Título na busca:** Política de assinatura do Caramelo (Code signing policy)
**Descrição na busca:** Quem aprova as versões do Caramelo, o que pode ser assinado e em que situação está a assinatura do instalador.

# Política de assinatura

Quem aprova cada versão do Caramelo e o que pode ser assinado.

## Situação atual

O instalador ainda não tem uma assinatura que o Windows reconheça. O plano é pedir a da SignPath Foundation, gratuita para projetos de código aberto. Esta página será atualizada quando houver resposta.

As atualizações feitas pelo próprio app já são conferidas com a chave do projeto antes de serem abertas.

## Quem responde pelo projeto

- **Autor e revisor:** Lucas Galvão Santos. Mudanças enviadas por outras pessoas são revisadas antes de entrar.
- **Aprovador:** Lucas Galvão Santos. Cada versão é aprovada à mão antes de ser assinada.

## O que pode ser assinado

Só o programa e os instaladores gerados a partir do código público do Caramelo. As bibliotecas de outros projetos vão junto como foram publicadas por eles.

## Privacidade

O Caramelo não envia seus documentos a ninguém. A página de privacidade diz quando ele usa a internet e como evitar.

## Code signing policy

Caramelo releases are not code signed yet. We plan to apply to SignPath Foundation.
- **Committer and reviewer:** Lucas Galvão Santos
- **Approver:** Lucas Galvão Santos
- **Privacy policy:** documents never leave the computer. Once a day the app asks GitHub whether a new version exists, and this can be turned off. Updates and image models are downloaded only after the user agrees. See the privacy page.

*A SignPath exige o termo "Code signing policy" na página inicial e na de download. O trecho em inglês é para quem avalia o pedido. Se o pedido for aceito, a página passa a dizer: "Free code signing provided by SignPath.io, certificate by SignPath Foundation".*

---

## Página não encontrada · `/404.html`

**Título:** Página não encontrada

# Esta página não existe

O endereço pode ter mudado ou ter sido digitado com algum erro.

**[ Ir para o início ]** · Ver a ajuda

This page does not exist. Go to the home page
Esta página no existe. Ir al inicio
Cette page n’existe pas. Aller à l’accueil

*Imagem:* o cachorro procurando.

---

## Cartão ao compartilhar

**Leia, marque e edite. Seus PDFs sem assinatura ou planos premium.**
Caramelo, leitor e editor de PDF para Windows

---

## Notas

### Outras opções para o título

| Opção | A favor | Contra |
|---|---|---|
| **Leia, marque e edite. Seus PDFs sem assinatura ou planos premium.** (escolhida pelo dono em 25/12/2026) | Diz o que faz e que é grátis | "Assinatura" também é o nome de uma função do app |
| Leia, marque e edite. Seus PDFs ficam com você. | Fala de confiança | Não diz que é grátis |
| O leitor de PDF que fica com você | Curta e ligada à marca | Não fala em marcar nem editar |
| Para ler PDF com o marca-texto na mão | Mostra bem o uso principal | Deixa de fora a privacidade |

### Busca

- **Termo principal proposto:** "leitor e editor de PDF grátis". Está no título, e a primeira frase da página o repete com outras palavras.
- **Termos de apoio:** marca-texto em PDF, preencher formulário PDF, PDF escaneado, juntar PDF, anonimizar PDF. Cada um aparece onde o recurso é explicado.
- **Não medi quantas pessoas buscam cada termo.** A escolha vem do que o app faz.

### Prova de confiança

Páginas assim costumam trazer depoimentos e números. O Caramelo ainda não tem nenhum, e inventar está fora de questão. No lugar, a página oferece o que dá para conferir: código aberto, limites ditos com clareza e a página de privacidade.

### De onde vem cada afirmação

| Afirmação | Fonte |
|---|---|
| Abas, original intocado, busca, impressão, formulários, senha | `ESPECIFICACAO.md`, seções 1 a 7 |
| Duas razões para usar a internet; dados guardados sem criptografia | `README.md` e `SECURITY.md` |
| Miniaturas dos recentes | `editor/janela.py`, `_guardar_capa` e `_limpar_recentes` |
| App não informa versão nem computador | `editor/atualizar.py`, função `_pedido` |
| Modelos somam 215 MB | `editor/recorte.py`, `ARQUIVOS` |
| Tamanhos e SHA-256 | `instalador/versao.json`, assinado, e os arquivos no GitHub |

### Idiomas

Este arquivo é a fonte, em português. As traduções ficam em `site/idiomas/en.json`, `es.json` e `fr.json`, uma por frase, e as das versões, em `novidades/`.
Quando uma frase muda aqui e na página, `gerar.py` para e diz quais faltam traduzir.

O que muda além da língua: fora do português não se fala em gov.br nem em CPF, e os nomes dos botões do Windows são os de cada idioma.

### Decidido em 25/12/2026

- No site, "marca-texto" e "marcar", nunca "grifo" ou "grifar".
- A página inicial fala das funcionalidades, logo depois da abertura e do marca-texto. O bloco "Para o PDF que aparece no meio do dia" saiu.
- O e-mail do projeto aparece na ajuda, junto do GitHub. O endereço é `pdfcaramelo@gmail.com` e fica em `EMAIL`, em `gerar.py`.
