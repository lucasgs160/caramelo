# Design system do Caramelo

Versão 1, de 24/12/2026. Transforma o guia da marca em valores e peças prontas para o site.
Para ver tudo funcionando, abra [index.html](index.html) no navegador.

## 1. Arquivos

| Arquivo | O que é | Editar à mão? |
|---|---|---|
| `valores.css` | Cores, letras, espaços e cantos, de dia e à noite | Sim |
| `pecas.css` | As peças | Sim |
| `pecas.js` | Copiar e enviar o endereço | Sim |
| `letras.css` | De onde vêm as letras | Sim; o site usa a versão dele |
| `modelo.html` | Texto e exemplos da página de consulta | Sim |
| `montar.py` | Gera os três abaixo | Sim |
| `index.html`, `icones.svg`, `nome.svg` | Resultado | Não |

Depois de mudar algo:

```powershell
.venv\Scripts\python.exe identidade\sistema\montar.py
```

```powershell
.venv\Scripts\python.exe -m pytest testes\test_sistema.py
```

O teste falha se as cores ou os ícones ficarem diferentes dos do app, se um par perder contraste, se uma peça usar uma cor escrita direto ou se a página de consulta estiver desatualizada.

## 2. Regras

1. **Só nomes, nunca valores.** Uma peça usa `var(--cor-texto)`, e não `#2B1A0F`.
2. **O app manda nas cores.** Elas mudam em `editor/tema.py` primeiro; `valores.css` acompanha.
3. **Um de cada por tela:** um botão principal, uma folha com orelha, um título com marca-texto e um cachorro além do logotipo.
4. **Sem sombra, degradê ou transparência.** A profundidade vem da borda e da dobra.
5. **Peça nova só quando o site precisar** e nenhuma combinação das atuais resolver.

## 3. Valores

### Cores e o nome delas no app

| Aqui | No app, de dia | No app, à noite | Uso |
|---|---|---|---|
| `--cor-pagina` | `barra` | `fundo` | Fundo da página |
| `--cor-painel` | `painel` | `painel` | Bloco discreto |
| `--cor-faixa` | `faixa` | `barra` | Bloco de destaque |
| `--cor-campo` | `campo` | `campo` | Botão comum |
| `--cor-borda`, `--cor-contorno` | igual | igual | Divisória; borda de controle |
| `--cor-texto`, `--cor-fraco` | igual | igual | Texto; texto secundário |
| `--cor-linha` | `foco` | `foco` | Foco, sublinhado, ícone de destaque |
| `--cor-realce`, `--cor-sobre-realce` | `realce`, `sobre` | igual | Botão principal e o texto dele |
| `--cor-marcado`, `--cor-passa` | igual | igual | Aviso; mouse em cima |
| `--cor-alerta` | `alerta` | `alerta` | Risco real |

Só existem no site: `--cor-realce-passa`, `--cor-realce-aperta` e `--cor-dobra`.

### Os outros

- **Letras:** título 1 (34 a 56), título 2 (26 a 34), título 3 (21), destaque (20), corpo (17) e miúdo (15). O app continua com 13, próprio para ferramentas.
- **Espaço:** nove passos, de 4 a 96, todos múltiplos de 4.
- **Cantos:** 4 para itens pequenos, 6 para controles e 9 para blocos, como no app. A folha com orelha tem cantos retos.
- **Movimento:** 120 ms na resposta ao mouse e 600 ms no marca-texto, que desliza uma vez. Com "reduzir movimento", nada se move.

## 4. Peças

| Peça | Classe | Variações | Quando usar |
|---|---|---|---|
| Logotipo | `logo` | `--grande` | Topo da página |
| Botão | `botao` | `--principal`, `--grande` | Uma ação. Principal: só a mais importante |
| Link | nenhuma | | Ir a outro lugar |
| Marca-texto | `grifo` | `--verde`, `--azul`, `--rosa`, `--laranja`, `--passa` | Uma ou duas palavras do título |
| Folha | `folha` | `--orelha` | Agrupar um assunto. Com orelha: "é aqui" |
| Aviso | `aviso` | `--alerta` | Explicar algo; alertar sobre um risco |
| Recurso | `recurso` | | Ícone, nome e uma frase |
| Passos | `passos` | | Instrução em ordem |
| Pergunta | `pergunta` | | Dúvida comum, que abre e fecha |
| Código | `codigo` | | SHA-256, com botão de copiar |
| Tela | `tela` | `--cao` | Imagem do app, com o cachorro apoiado |
| Topo, menu e rodapé | `topo`, `menu`, `rodape` | | Toda página |

De apoio: `area`, `secao`, `grade`, `pilha`, `destaque`, `miudo`, `icone`, `pular`, `so-leitor`, `so-celular` e `so-computador`.

### Botão

| Estado | Aparência |
|---|---|
| Normal | Principal em caramelo; comum com borda |
| Mouse em cima | Um tom mais claro |
| Apertado | Um tom mais forte |
| Foco do teclado | Contorno de 2, afastado 3 |
| Ligado (`aria-pressed="true"`) | Fundo marcado e borda caramelo |

- **Sem estado desativado.** Se a ação não está disponível, o botão não aparece ou explica o motivo.
- **`<a>` leva a um lugar; `<button>` faz algo na página.** Baixar é `<a>`.
- **Texto:** verbo e complemento, como "Baixar para Windows". Nunca "Clique aqui".

### Marca-texto

- Usa `<mark>`. Alguns leitores de tela não anunciam o destaque, então a frase precisa fazer sentido sem ele.
- O texto fica escuro também à noite.
- `--passa` só na abertura da página inicial.

### Folha com orelha

- A dobra fica sempre no alto, à direita, a 45°.
- No celular, o texto começa abaixo dela.
- No alto contraste do Windows, a dobra some e entra uma borda.

### Pergunta

- Usa `<details>`, que já funciona com o teclado e sem JavaScript.
- A pergunta é escrita como a pessoa falaria: "Funciona no celular?".

### Copiar e enviar

- Os botões começam com `hidden`, e `pecas.js` os mostra. Sem JavaScript, resta o texto para copiar à mão.
- Se o navegador negar a cópia, o botão diz "Selecione e copie".

## 5. O que foi conferido no app

O app já é coeso. As diferenças achadas são pequenas, e **nada foi mudado nele**.

| Achado | Gravidade | Sugestão |
|---|---|---|
| A cor de link do tema (`QPalette.Link`) é o caramelo, com contraste de 2,4 sobre o fundo claro. Não achei links `<a href>` nas janelas do app hoje | Baixa | Trocar por `foco`, que tem 4,5, antes de usar links em janelas |
| Seis medidas de canto: 2, 4, 5, 6, 7 e 9 | Baixa | 4, 6 e 9 bastam; 2 e 7 vêm de peças redondas pequenas |
| Cores escritas fora do tema em nove arquivos. A maior parte parece ser cor do documento, e não da tela; não examinei uma a uma | Baixa | Rever quando mexer nessas telas |
| O botão principal não muda com o mouse em cima | Baixa | Usar `#E3AC67`, como no site |

## 6. Conferências feitas

- Telas de dia e à noite em 1280 pontos, e de dia no celular (375), sem nada passando da largura.
- Teclado: link de pular, pergunta e botão de copiar.
- Alvos: todo botão, pergunta e link do menu com 44 pontos ou mais no celular.
- Contraste: 18 pares nos dois modos e as cinco cores de marca-texto.

**Falta conferir:** leitor de tela, alto contraste do Windows, Firefox, Safari e a cópia bem-sucedida, porque o navegador de teste bloqueia a área de transferência.

## 7. Quando mudar

- **Valor ou aparência:** mude, rode o teste e anote abaixo.
- **Nome de peça:** mantenha o antigo por uma versão do site.
- **Desenho do cachorro:** troque os arquivos em `identidade/` e rode `montar.py`.

### Histórico

- **1 (24/12/2026):** primeira versão, com o que as cinco páginas do site precisam.
