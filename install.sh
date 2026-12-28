#!/bin/bash
# SwitchCleaner • version contrôlée du code à installer
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID == 0 ]] || { echo "Lance sudo bash install-switchcleaner.sh"; exit 1; }
rev=f6a37967db6ca6ca3d5948b27a332d0cc22634b3
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
curl -fsSL --retry 3 --proto '=https' --proto-redir '=https' "https://codeload.github.com/7cf7231322/SwitchCleaner/tar.gz/$rev" -o "$tmp/release.tar.gz"
tar --no-same-owner -xzf "$tmp/release.tar.gz" -C "$tmp"
cd "$tmp/SwitchCleaner-$rev"
sha256sum --check <<'HASHES'
f4cd10926a342510a7f4d4df3b6f7cc1bbdcbdf2ee9c965401aeb06864a98ab9  app.py
af78239d54108360a7b0cce9424768add198de9a8fe4da20c55bc8d96399e21a  local.py
3d1e55237f2d75c4c046cb47d4d649bf13e86f205047659405e5cca3cb9c916b  serial_manager.py
90d351c6f2c960d272968547ca2fe37b1e3bd5939dfeb96334650d94d1c69494  setup.sh
d23297bc406a8369643a3b4097293f8a864b14e5ba87338462a1d7597d4c4b45  drivers.sh
ba358008ae01dc3b66cef15c3e69d4e1e553d2b1638ae2cb4db40343a98d6112  tunnel.sh
3093f2ae6db8365c1c34ab36ac05662e558eb6880994aefc87e9d211be73abdb  switchcleaner
576dce37e05096442bf72f6dcb007ec6ed09e3bc0919669ee6758cad8cf9f9ce  switchcleaner-tunnel.service
15572900a060bc39970d7a1ca277594c6b66bb453497f8e2f47dcccfc1414551  switchcleaner.service
b5c0722663cc5bd22adf094c5924918c1c7db55ff1b32e76ee14ec7b4b0ede3c  static/app.js
8309cd345e5526243e0b36bdce04167c3d8a98f9a5fcfc3cff73288bbfdc9780  static/style.css
8feebea9e25a15a38cee632ca6870983276678baa6ec75b86d2a3a36646d15b4  templates/index.html
ffcf11a71a25064ef8741d1110e6bcc250982e2284f565ff9b8ec61b932946f7  templates/login.html
HASHES
bash ./setup.sh
