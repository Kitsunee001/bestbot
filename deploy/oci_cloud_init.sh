#!/bin/bash
# BestBot on an Oracle Cloud Always Free server: cloud-init user data, run once as root at first boot.
# The server package comes from a time-limited read link (@PAR_URL@ is filled in by tools/deploy_oci.py).
# Alerts and paper results only: it never places orders. The log is in the console and /var/log/bestbot-install.log.
set -euo pipefail
exec > >(tee -a /var/log/bestbot-install.log /dev/console) 2>&1
echo "BESTBOT INSTALL STARTED"
id bestbot >/dev/null 2>&1 || useradd -m -s /bin/bash bestbot
mkdir -p /opt/bestbot
cd /opt/bestbot
for i in 1 2 3 4 5; do curl -sfL -o BestBot-server.zip "@PAR_URL@" && break; sleep 20; done
apt-get update -y
apt-get install -y unzip
rm -rf app
unzip -q BestBot-server.zip -d app
chown -R bestbot:bestbot /opt/bestbot
cd app
BESTBOT_USER=bestbot bash deploy/install_linux.sh
chown -R bestbot:bestbot /opt/bestbot
echo "BESTBOT INSTALLED"
sleep 90                                        # let the service start and run its first pass, then show it
systemctl --no-pager --lines=0 status bestbot || true
journalctl -u bestbot -n 25 --no-pager || true
echo "BESTBOT STATUS SHOWN"
