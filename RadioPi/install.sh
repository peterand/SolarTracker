#!/usr/bin/env bash
# Installerar internetradion som en systemd-tjänst (kör som vanlig användare, inte root).
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"

sudo apt update
sudo apt install -y mpv python3-venv python3-flask bluez \
  pipewire pipewire-pulse wireplumber libspa-0.2-bluetooth

python3 -m venv --system-site-packages "$DIR/.venv"
"$DIR/.venv/bin/pip" install -q -r "$DIR/requirements.txt"

# Låt tjänsten leva utan inloggad session (PipeWire är en användartjänst).
sudo loginctl enable-linger "$USER"

mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/radio.service" <<UNIT
[Unit]
Description=Internetradio med Bluetooth
After=pipewire.service wireplumber.service bluetooth.target
Wants=pipewire.service wireplumber.service

[Service]
ExecStart=$DIR/.venv/bin/python $DIR/radio.py
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
UNIT

systemctl --user daemon-reload
systemctl --user enable --now radio.service
echo "Klart! Öppna http://$(hostname).local:8080 från mobilen/datorn."
