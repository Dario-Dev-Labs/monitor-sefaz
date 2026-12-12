#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$APP_DIR/.venv"
AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"

if [[ "$(. /etc/os-release && echo "$VERSION_ID")" != "24.04" ]]; then
    echo "Aviso: o instalador foi preparado para Ubuntu 24.04."
fi

sudo apt update
sudo apt install -y python3 python3-venv python3-tk python3-gi \
    gir1.2-ayatanaappindicator3-0.1

# O PyGObject fornecido pelo Ubuntu fica em dist-packages; exponha-o ao venv
# para que o backend AppIndicator do pystray possa importar AyatanaAppIndicator3.
python3 -m venv --system-site-packages "$VENV_DIR"
"$VENV_DIR/bin/python" -m pip install --upgrade pip
"$VENV_DIR/bin/python" -m pip install -r "$APP_DIR/requirements.txt"

mkdir -p "$AUTOSTART_DIR"
cat > "$AUTOSTART_DIR/monitor-sefaz.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Monitor SEFAZ
Comment=Monitor de disponibilidade dos serviços da SEFAZ
Exec=$VENV_DIR/bin/python $APP_DIR/monitor_sefaz.pyw
Path=$APP_DIR
Terminal=false
X-GNOME-Autostart-enabled=true
EOF

echo "Instalação concluída. Execute: $VENV_DIR/bin/python $APP_DIR/monitor_sefaz.pyw"
echo "O app também iniciará automaticamente na próxima sessão GNOME."
