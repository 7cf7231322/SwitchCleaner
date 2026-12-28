#!/bin/bash
# SwitchCleaner • version contrôlée du code à installer
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID == 0 ]] || { echo "Lance sudo bash install-switchcleaner.sh"; exit 1; }
rev=ee48349eca2a7b1c529470df59ee88f9da175e44
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
curl -fsSL --retry 3 --proto '=https' --proto-redir '=https' "https://codeload.github.com/7cf7231322/SwitchCleaner/tar.gz/$rev" -o "$tmp/release.tar.gz"
tar --no-same-owner -xzf "$tmp/release.tar.gz" -C "$tmp"
cd "$tmp/SwitchCleaner-$rev"
sha256sum --check <<'HASHES'
ff0376c9ddaecbd017d6dc34c132c16089cc7bc4ad55f39150e147f5ee5ff091  app.py
f26da959b57b75d2916b71443004db557ec412eeaa2c163ee545b34365014095  local.py
c6f504cfd6d369dc48cda246a9f2662823e163e65d0a1a63d5c54b6775f11920  recovery.py
153ee6589db05786afda7accc546c76045b03083e94ecee9e846a2ab96c4e385  serial_manager.py
96715a68566a8c0b356ab87680d86372fad04bcf7d5bc8228d9104ed4d85762d  setup.sh
d23297bc406a8369643a3b4097293f8a864b14e5ba87338462a1d7597d4c4b45  drivers.sh
ba358008ae01dc3b66cef15c3e69d4e1e553d2b1638ae2cb4db40343a98d6112  tunnel.sh
1fe86121c450f1edcbb84e7e1e26e899f47d78693e1b6f4d6a2f6546abb2435d  switchcleaner
576dce37e05096442bf72f6dcb007ec6ed09e3bc0919669ee6758cad8cf9f9ce  switchcleaner-tunnel.service
15572900a060bc39970d7a1ca277594c6b66bb453497f8e2f47dcccfc1414551  switchcleaner.service
31913191b49961bb7327758be4518e0c246521395a7bc04b7985e6838eeab936  static/app.js
738d0253368d826b86133fef876dd2c61a01c5a09bd7f0e17bff4fc3287c03d0  static/style.css
a49356798c0e5623966939019d11122aa7399acebc64dc452857a8c4cfb374b2  templates/index.html
ffcf11a71a25064ef8741d1110e6bcc250982e2284f565ff9b8ec61b932946f7  templates/login.html
HASHES
bash ./setup.sh
