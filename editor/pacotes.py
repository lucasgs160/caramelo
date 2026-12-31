"""O Ghostscript, que converte para PDF/A e PDF/X: de onde vem e como conferir. Sem nada pesado, para o processo que converte abrir rápido."""

PACOTE = "gs10081w64.exe"  # o instalador oficial. Ele não é executado: só a biblioteca sai de dentro dele
ORIGEM = "https://github.com/ArtifexSoftware/ghostpdl-downloads/releases/download/gs10081/"
TAMANHO, SOMA = 65097816, "e661bfbbbbbd3935a5b6f26dd5e5856e3b1434288178a1132be1cdd5fc28adb8"
DLL = "gsdll64-10.08.1.dll"
DLL_TAMANHO, DLL_SOMA = 25067520, "5e9c29df83628ed199a8fd9d69baeb89eed8cc793c6d0eababb89b8b2dfd1e52"
SEM_BIBLIOTECA = 3  # como o conversor sai quando o arquivo baixado sumiu ou não é mais igual ao original
