# Segurança

## Avisar sobre uma falha

Se você achou um jeito de um PDF, uma imagem ou uma atualização prejudicar quem usa o Caramelo, **não abra um aviso público**. Use **Security > Report a vulnerability**, na página do projeto no GitHub: só os responsáveis leem.

Conte a versão (ela aparece no fim do menu do Caramelo), o que acontece e como repetir. Se puder, mande um arquivo de exemplo sem dados pessoais.

Só a versão mais recente recebe correções.

## O que o app procura garantir

- Um PDF não executa programas. Os links dele só abrem sites e e-mail, e só quando você clica.
- Abrir um PDF não acessa a internet nem arquivos fora dele. Colar um texto copiado de um site também não.
- Os modelos de recorte só são usados se forem iguais aos originais (SHA-256).
- Uma atualização só é aberta se tiver sido assinada com a chave do projeto, que fica fora do GitHub, e se for mais nova que a versão em uso.
- O que é anonimizado é apagado do arquivo salvo, e não apenas coberto. Confira sempre o resultado antes de enviar um documento sigiloso.

Os testes disso estão em `testes/test_seguranca.py`, `testes/test_atualizar.py` e `testes/test_anonimizar.py`. `empacotar/provar.py` repete os ataques conhecidos no programa pronto.

## Limites conhecidos

- O leitor de PDF (MuPDF) roda no mesmo processo do app, sem isolamento.
- As abas abertas ficam guardadas sem criptografia em `%LOCALAPPDATA%\Caramelo`, com o conteúdo dos documentos. Fechar a aba apaga a cópia.
