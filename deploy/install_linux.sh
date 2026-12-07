#!/usr/bin/env bash
# BestBot on a Linux server (Ubuntu 24.04 LTS recommended). Alerts and paper results only: it never places orders.
# Run from the BestBot folder:   bash deploy/install_linux.sh
set -euo pipefail
cd "$(dirname "$0")/.."
DIR="$(pwd)"
ME="${BESTBOT_USER:-$(id -un)}"          # the account the services run as (gce_startup.sh uses "bestbot")

echo "== System packages"
sudo apt-get update -y
sudo apt-get install -y python3 python3-venv python3-pip

# Small free servers have 1 GB of memory: add 1 GB of swap so installs and data loads don't run out.
if [ "$(awk '/MemTotal/ {print $2}' /proc/meminfo)" -lt 1500000 ] && ! swapon --show | grep -q /swapfile; then
  echo "== Adding a 1 GB swap file"
  sudo fallocate -l 1G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "== Python environment"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

if [ ! -f bestbot.env ]; then
  printf '# Phone alerts: paste your Discord webhook URL after the = sign (never share it).\nQTR_WEBHOOK_URL=\n' > bestbot.env
fi
chmod 600 bestbot.env

echo "== Services"
for unit in bestbot.service bestbot-paper.service bestbot-paper.timer; do
  sed -e "s#@DIR@#$DIR#g" -e "s#@USER@#$ME#g" "deploy/$unit" | sudo tee "/etc/systemd/system/$unit" >/dev/null
done
sudo systemctl daemon-reload
sudo systemctl enable --now bestbot.service bestbot-paper.timer

echo "== Self-test"
.venv/bin/python bestbot.py check
echo
echo "Done. BestBot runs as a service and restarts by itself."
echo "  Phone alerts: nano $DIR/bestbot.env  (paste the webhook URL), then: sudo systemctl restart bestbot"
echo "  Live log:     journalctl -u bestbot -f"
echo "  Paper:        $DIR/.venv/bin/python $DIR/bestbot.py paper"
