#!/bin/bash
# Instala ou abre o Caramelo em um Linux limpo e o prova como a pessoa usaria. Só para os contêineres da rotina do GitHub: instala programas.
#   provar.sh deb|appimage [wayland]
set -euo pipefail
tipo=$1; tela=${2:-x11}
. /etc/os-release; echo "== $PRETTY_NAME, $tipo, $tela"
mkdir -p /tmp/provas
falta() { echo "::error::$PRETTY_NAME, $tipo: $1"; exit 1; }

if command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  pegar() { apt-get install -y -qq --no-install-recommends "$@" >/tmp/apt.log 2>&1 || { tail -20 /tmp/apt.log; falta "não instalou: $*"; }; }
else
  pegar() { dnf install -y -q --setopt=install_weak_deps=False "$@" >/tmp/dnf.log 2>&1 || { tail -20 /tmp/dnf.log; falta "não instalou: $*"; }; }
fi

if [ "$tipo" = deb ]; then
  pegar ./instalador/*.deb  # primeiro e sozinho: o que ele não pediu ainda não está aqui
  exe=/usr/bin/caramelo; pasta=/usr/lib/caramelo
else
  cp instalador/*.AppImage /tmp/Caramelo.AppImage; chmod +x /tmp/Caramelo.AppImage
  exe=/tmp/Caramelo.AppImage; export APPIMAGE_EXTRACT_AND_RUN=1  # um contêiner não deixa montar o disco
  (cd /tmp && ./Caramelo.AppImage --appimage-extract >/dev/null); pasta=/tmp/squashfs-root/usr/lib/caramelo
  if command -v dnf >/dev/null; then  # o que um Fedora com tela já tem
    pegar libglvnd-glx libglvnd-egl libglvnd-opengl fontconfig freetype dbus-libs glib2 libX11 libX11-xcb libxcb cups-libs libwayland-client libwayland-cursor libwayland-egl ca-certificates
  else
    pegar $(dpkg-deb -f instalador/*.deb Depends | tr ',' '\n' | sed 's/|.*//; s/(.*//')  # os nomes do Debian 12
  fi
fi

echo "== bibliotecas que o sistema não tem"
find "$pasta" -type f \( -name '*.so*' -o -name caramelo \) ! -name libqgtk3.so -print0 | while IFS= read -r -d '' f; do
  LD_LIBRARY_PATH="$pasta/_internal" ldd "$f" 2>&1 | grep -E 'not found|version .* not found' | sed "s|^|${f#"$pasta"/}:|" || true
done | tee /tmp/falta.txt
[ ! -s /tmp/falta.txt ] || falta "faltam bibliotecas"

if command -v dnf >/dev/null; then pegar python3 xorg-x11-server-Xvfb openbox dejavu-sans-fonts ImageMagick procps-ng
else pegar python3 xvfb xauth openbox fonts-dejavu-core imagemagick x11-utils procps desktop-file-utils shared-mime-info libglib2.0-bin; fi

if [ "$tela" = wayland ]; then
  pegar weston
  export XDG_RUNTIME_DIR=/tmp/wl; mkdir -pm700 /tmp/wl
  weston --backend=headless-backend.so --socket=wayland-9 --idle-time=0 >/tmp/weston.log 2>&1 &
  sleep 4; [ -S /tmp/wl/wayland-9 ] || { cat /tmp/weston.log; falta "o Weston não abriu"; }
  export WAYLAND_DISPLAY=wayland-9 QT_QPA_PLATFORM=wayland
else
  Xvfb :9 -screen 0 1366x768x24 >/dev/null 2>&1 &
  export DISPLAY=:9; sleep 2; openbox >/dev/null 2>&1 &
  sleep 1
fi
CARAMELO_PROVA_REDE=1 python3 empacotar/provar.py "$exe"

if [ "$tipo" = deb ] && [ "$tela" = x11 ]; then
  echo "== menu, ícone e tipo de arquivo"
  desktop-file-validate /usr/share/applications/caramelo.desktop
  m=$(gio mime application/pdf 2>&1 || true); [[ $m == *caramelo.desktop* ]] || falta "não aparece em Abrir com: $m"
  [ -f /usr/share/icons/hicolor/256x256/apps/caramelo.png ] || falta "sem ícone"
  printf '%%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 500]>>endobj trailer<</Root 1 0 R>>' > "/tmp/um ação.pdf"
  LANG=pt_BR.UTF-8 setsid caramelo >/tmp/saida.txt 2>&1 & sleep 7
  import -window root /tmp/provas/inicio.png
  LANG=pt_BR.UTF-8 gio launch /usr/share/applications/caramelo.desktop "/tmp/um ação.pdf"; sleep 5  # como o gerenciador de arquivos
  import -window root /tmp/provas/pdf.png
  janelas=$(xwininfo -root -tree); cat /tmp/saida.txt
  # pela classe, e com tamanho de janela: há outras, internas do Qt, e o xwininfo não escreve títulos com acento
  echo "$janelas" | grep -F '("caramelo" "Caramelo")' | grep -E ' [0-9]{3,}x[0-9]{3,}\+' || { echo "$janelas"; falta "o sistema não liga a janela ao ícone"; }
  pkill -f /usr/lib/caramelo || true; sleep 1
  echo "== desinstalar"
  apt-get remove -y -qq caramelo >/dev/null; [ ! -e /usr/lib/caramelo ] && [ ! -e /usr/bin/caramelo ] || falta "sobrou algo depois de desinstalar"
  [ -d "$HOME/.local/share/caramelo" ] || falta "os dados da pessoa sumiram"
fi
echo "== PRONTO"
