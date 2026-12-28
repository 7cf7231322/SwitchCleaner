#!/bin/bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID == 0 ]] || { echo 'Lance sudo bash setup.sh'; exit 1; }
[[ -d /run/systemd/system ]] || { echo 'Debian avec systemd actif est requis.'; exit 1; }
cd -- "$(dirname -- "$0")"
echo 'Installation des dépendances Debian et outils USB…'
apt-get update
apt-get install -y --no-install-recommends python3 python3-flask python3-waitress python3-serial python3-tk kmod usbutils udev psmisc ca-certificates curl
getent group dialout >/dev/null || groupadd --system dialout
if ! id switchcleaner >/dev/null 2>&1; then
    useradd --system --user-group --home-dir /var/lib/switchcleaner --no-create-home --shell /usr/sbin/nologin switchcleaner
fi
[[ $(id -u switchcleaner) != 0 && $(id -gn switchcleaner) == switchcleaner ]] || { echo 'Conflit de compte switchcleaner'; exit 1; }
usermod -aG dialout switchcleaner
dest=/opt/switchcleaner
install -d -m 0755 "$dest" "$dest/static" "$dest/templates"
install -d -m 0750 -o root -g switchcleaner /etc/switchcleaner
install -d -m 0700 -o switchcleaner -g switchcleaner /var/lib/switchcleaner
install -m 0644 app.py serial_manager.py recovery.py local.py drivers.sh tunnel.sh "$dest/"
install -m 0644 static/* "$dest/static/"
install -m 0644 templates/* "$dest/templates/"
install -m 0755 switchcleaner /usr/local/bin/switchcleaner
install -m 0644 switchcleaner*.service /etc/systemd/system/
if [[ ! -s /etc/switchcleaner/auth.json ]]; then
    python3 -E -s -B "$dest/app.py" set-password </dev/tty
fi
chown root:switchcleaner /etc/switchcleaner/auth.json
chmod 0640 /etc/switchcleaner/auth.json
bash "$dest/drivers.sh" --load
systemctl daemon-reload
systemctl enable switchcleaner.service
systemctl restart switchcleaner.service
curl --noproxy '*' -fsS --retry 8 --retry-connrefused --retry-delay 1 http://127.0.0.1:8765/login -o /dev/null || { journalctl -u switchcleaner -n 20 --no-pager; exit 1; }
echo 'SwitchCleaner disponible sur http://127.0.0.1:8765'
echo 'Pour le tunnel, configure Access puis lance sudo switchcleaner tunnel'
echo 'Pour le terminal local, utilise sudo switchcleaner ou un compte du groupe dialout.'
