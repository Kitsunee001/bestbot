#!/bin/bash
# BestBot on a Google Cloud VM. It runs as root at each boot (the instance's startup-script) and installs BestBot
# once: the server package comes from the project's storage bucket, named in the metadata key "bestbot-bucket".
# Alerts and paper results only: it never places orders. The log is in the serial console and in
# /var/log/bestbot-install.log.
set -euo pipefail
exec > >(tee -a /var/log/bestbot-install.log) 2>&1
MARK=/opt/bestbot/.installed
if [ -f "$MARK" ]; then echo "BestBot already installed"; exit 0; fi
md() { curl -sf -H "Metadata-Flavor: Google" "http://metadata.google.internal/computeMetadata/v1/$1"; }
BUCKET="$(md instance/attributes/bestbot-bucket)"
TOKEN="$(md instance/service-accounts/default/token | python3 -c 'import sys, json; print(json.load(sys.stdin)["access_token"])')"
id bestbot >/dev/null 2>&1 || useradd -m -s /bin/bash bestbot
mkdir -p /opt/bestbot
cd /opt/bestbot
curl -sf -H "Authorization: Bearer $TOKEN" -o BestBot-server.zip \
  "https://storage.googleapis.com/storage/v1/b/${BUCKET}/o/BestBot-server.zip?alt=media"
apt-get update -y
apt-get install -y unzip
rm -rf app
unzip -q BestBot-server.zip -d app
chown -R bestbot:bestbot /opt/bestbot
cd app
BESTBOT_USER=bestbot bash deploy/install_linux.sh
chown -R bestbot:bestbot /opt/bestbot
touch "$MARK"
echo "BESTBOT INSTALLED"
sleep 90                                        # let the service start and run its first pass, then show it
systemctl --no-pager --lines=0 status bestbot || true
journalctl -u bestbot -n 25 --no-pager || true
echo "BESTBOT STATUS SHOWN"
