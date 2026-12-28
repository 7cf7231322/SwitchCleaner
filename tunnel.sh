#!/bin/bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID == 0 ]] || { echo "Utilise sudo switchcleaner tunnel"; exit 1; }
conf=/etc/switchcleaner
echo "Crée un tunnel géré dans Cloudflare Zero Trust avec le service HTTP http://127.0.0.1:8765."
echo "Protège le nom public par une application Access avec une règle Allow limitée à tes comptes."
echo "Active la validation Access dans les paramètres de la route du tunnel. Utilise un tunnel dédié."
read -r -p "Access et la route sont configurés ? Tape OUI pour poursuivre : " answer </dev/tty
[[ $answer == OUI ]] || exit 1
if [[ ! -x /usr/bin/cloudflared ]] || ! /usr/bin/cloudflared tunnel run --help | grep -q -- '--token-file'; then
    key=$(mktemp)
    trap 'rm -f "$key"' EXIT
    curl -fsSL --proto '=https' --proto-redir '=https' https://pkg.cloudflare.com/cloudflare-main.gpg -o "$key"
    install -m 644 "$key" /usr/share/keyrings/cloudflare-main.gpg
    echo 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main' >/etc/apt/sources.list.d/cloudflared.list
    apt-get update
    apt-get install -y cloudflared
fi
read -r -s -p "Token du tunnel (masqué) : " token </dev/tty
echo
[[ $token =~ ^[A-Za-z0-9_+/=-]{40,}$ ]] || { echo "Token invalide. Colle seulement le token."; exit 1; }
umask 077
printf '%s' "$token" > "$conf/tunnel.token.new"
unset token
mv "$conf/tunnel.token.new" "$conf/tunnel.token"
systemctl enable switchcleaner-tunnel.service
systemctl restart switchcleaner-tunnel.service
echo "Vérifie le statut Healthy du connecteur et l'écran Access depuis une fenêtre privée."
