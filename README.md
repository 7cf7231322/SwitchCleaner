# SwitchCleaner

Console série pour Debian 12 et 13 (amd64 et arm64), en français. Permet de diagnostiquer un câble, ouvrir plusieurs consoles, capturer leur sortie et préparer un switch pour sa remise en service. Les opérations matérielles restent à valider sur ton installation.

## Installation

Sur Debian avec systemd, curl, sudo et les certificats HTTPS installés, lance la commande suivante.

```bash
curl -fsSL https://raw.githubusercontent.com/7cf7231322/SwitchCleaner/main/install.sh -o install-switchcleaner.sh && sudo bash install-switchcleaner.sh
```

Le script s'exécute en administrateur. Lis-le avant de le lancer sur une machine sensible. En root, retire sudo. Une copie complète du dépôt permet aussi de lancer `sudo bash setup.sh`. L’installation utilise APT, demande un mot de passe local de 12 caractères minimum et démarre le service sur **http://127.0.0.1:8765**. Une nouvelle installation conserve les identifiants et les sauvegardes. Elle redémarre le service et ferme les consoles ouvertes.

## Premier branchement RS-232

1. Relie le port série du PC au port **Console** du switch avec le câble adapté au modèle. Vérifie le brochage. Une prise RJ45 console n’est pas un port réseau. Ne raccorde pas directement du RS-232 à un UART TTL.
2. Lance `sudo switchcleaner drivers`. Vérifie les lignes UART et les processus utilisant le port. Le port natif est généralement `/dev/ttyS0` ou `/dev/ttyS1`. Une entrée UART inconnue peut correspondre à un port inexistant. Ne désactive pas une console Linux utilisée pour administrer ta machine.
3. Dans le panneau web, choisis le port puis les paramètres indiqués par le constructeur. Un premier essai courant est **9600 bauds, 8N1, sans contrôle de flux**. Connecte puis appuie sur Entrée. Si les caractères sont illisibles, déconnecte et ajuste la vitesse. Aucun port n'est ouvert automatiquement.
4. Si le serveur Debian est distant, utilise le tunnel ci-dessous ou une redirection SSH comme `ssh -L 8765:127.0.0.1:8765 utilisateur@serveur` puis ouvre l'adresse locale.

Le pilote UART natif (souvent 8250/16550) est habituellement intégré au noyau. Pour les convertisseurs USB, le diagnostic charge les modules disponibles pour FTDI, CH340/341, CP210x, PL2303 et CDC-ACM. Il signale les modules manquants. Dans ce cas installe les modules correspondant exactement au noyau actif de ta distribution. Le script ne change pas le noyau et ne désactive aucun service de console. Les ports ttyUSB, ttyACM et ttyAMA sont également acceptés.

## Interfaces

| Commande | Fonction |
| --- | --- |
| `sudo switchcleaner` | Menu local, utilisable en SSH |
| `switchcleaner ports` | Inventaire des ports |
| `sudo switchcleaner cli` | Terminal ligne par ligne, avec /secret, /espace, /capture, /backup, /effacer et /fin |
| `sudo switchcleaner auto` | Estimation passive de la vitesse si le switch émet des données |
| `switchcleaner gui` | Fenêtre graphique Tk, terminal et capture locale |
| `sudo switchcleaner drivers` | Pilotes, ports et processus |
| `sudo switchcleaner password` | Changement du mot de passe et redémarrage du service |
| `switchcleaner status`, `sudo switchcleaner logs` | État du service et journal des événements |

Pour accéder directement au port depuis la GUI ou le terminal sans sudo, ajoute ton compte à dialout avec `sudo usermod -aG dialout "$USER"` puis reconnecte ta session. Ce groupe donne accès aux ports série. Le service web a déjà cet accès. Ferme le port dans une interface avant de le reprendre dans une autre.

## Cloudflare Tunnel facultatif

1. Dans Cloudflare Zero Trust, crée une application Access auto-hébergée pour ton sous-domaine et une règle Allow limitée à tes comptes. Active le MFA chez ton fournisseur d’identité.
2. Crée un tunnel dédié géré à distance et une route publique pour ce nom vers **HTTP** `127.0.0.1:8765`. Active la validation Access dans les paramètres de la route, avec le nom d'équipe et l’AUD de l’application. Évite les règles Bypass.
3. Lance `sudo switchcleaner tunnel` sur Debian. Le script installe cloudflared depuis le dépôt APT officiel si nécessaire et demande uniquement le token du tunnel en saisie masquée. Ne partage jamais ce token. Il est lu par systemd depuis un fichier root en mode 600.
4. Ouvre l’URL HTTPS dans une fenêtre privée, vérifie le contrôle Access puis saisis le mot de passe SwitchCleaner. Si le panneau est accessible sans passer par Access, coupe le tunnel avec `sudo switchcleaner tunnel-off` et vérifie tes règles. Le service reste local. Diagnostic avec `sudo journalctl -u switchcleaner-tunnel -n 40`.

Le script ne modifie pas le compte Cloudflare. La vérification Access se configure chez Cloudflare. Le panneau possède son propre mot de passe et une protection CSRF. Tous les utilisateurs authentifiés ont les mêmes droits et partagent les consoles. Réserve ce service à un administrateur de confiance. Ferme les ports avant de quitter le panneau. Le terminal manuel peut envoyer des commandes destructrices, sans filtrage.

## Sauvegarde et nettoyage

Travaille sur du matériel autorisé, isolé du réseau de production. Une réinitialisation peut interrompre les connexions et effacer des données irrécupérables. Vérifie physiquement le switch et conserve une copie hors machine avant tout effacement.

- **Cisco Catalyst 2960 IOS pris en charge**. Passe au prompt EXEC privilégié, par exemple `Switch#`, puis utilise la sauvegarde Cisco. Elle désactive la pagination de cette session et lit la version, les configurations active et de démarrage et un inventaire des VLAN. Vérifie le fichier téléchargé. Le bouton d’effacement ne s’active que si le modèle et le numéro de série sont reconnus et la capture vérifiée. Le délai est de trois minutes. Une saisie ou une nouvelle sortie série invalide l’opération. Retape exactement `EFFACER /dev/ttyS0` en adaptant le port. Le programme contrôle à nouveau le numéro puis envoie `erase startup-config`. Lis les éventuelles demandes du switch avant de répondre. Le switch peut appliquer la commande immédiatement.
- **VLAN et redémarrage**. L’effacement ne constitue pas un retour usine complet. Sur un **WS-C2960 classique autonome** reconnu, attends le retour au prompt privilégié et demande la deuxième étape avec `VLAN /dev/ttyS0`. L’assistant vérifie l’absence de configuration de démarrage, contrôle le numéro de série et cible exclusivement `flash:vlan.dat` si présent. L’inventaire texte des VLAN n’est pas une copie restaurable de ce fichier. Vérifie les confirmations sur le switch. La troisième étape, `REDEMARRER /dev/ttyS0`, vérifie l’absence des deux éléments puis demande le redémarrage. Ne réenregistre pas l’ancienne configuration. La séquence expire après dix minutes. En CLI, utilise /vlan puis /redemarrer. Vérifie le résultat après redémarrage. Cette procédure ne supprime pas tous les journaux, clés ou fichiers personnels. Elle ne formate pas la flash et ne touche pas au firmware. Les autres variantes nécessitent une procédure manuelle pour ces deux étapes.
- **Autres modèles**. Cisco, HP/HPE/Aruba, Dell, Huawei, Juniper, D-Link, Netgear et TP-Link ont des indices de détection par texte. Utilise la console manuelle et les commandes de lecture adaptées au modèle. La capture brute est limitée aux 2 derniers millions de caractères et ne garantit pas une sauvegarde restaurable.

Les captures peuvent contenir des secrets. Elles sont en clair dans `/var/lib/switchcleaner/backups` ou dans le dossier personnel pour la CLI et la GUI. Protège les copies et supprime les anciennes selon tes besoins. Le journal enregistre les actions du panneau, sans recopier les commandes.

## Mot de passe inconnu

Ouvre le guide dans le panneau ou utilise `switchcleaner guide`, le bouton Guide de la GUI ou /aide dans la console. L’outil détecte les invites de connexion et le prompt du chargeur de démarrage. Il ne tente aucun mot de passe et ne transmet aucune commande au démarrage. Le guide physique est limité aux modèles du [manuel Cisco 2960](https://www.cisco.com/c/en/us/td/docs/switches/lan/catalyst2960/software/release/15-2_2_e/command/reference/cr_2960/bootldr.pdf). Vérifie l’étiquette avant d’utiliser MODE. Sur un autre appareil, suis la documentation de sa référence. Si l’accès est verrouillé, une sauvegarde peut être impossible et il peut être nécessaire de faire intervenir l’administrateur ou le constructeur.

## Tests sans matériel

```bash
python3 -m unittest discover -s tests -v
```

Les tests utilisent une paire de pseudo-terminaux Linux et le client Flask. Ils ne valident pas le câblage, les versions IOS réelles, le démarrage systemd ou un tunnel en production.

[Cloudflare, paramètres du tunnel](https://developers.cloudflare.com/tunnel/reference/run-parameters/) · [Dépôt APT Cloudflare](https://pkg.cloudflare.com/) · [Cisco, fichiers de configuration 2960](https://www.cisco.com/c/en/us/td/docs/switches/lan/catalyst2960/software/release/15-2_2_e/configuration/guide/b_1522e_2960_2960c_2960s_2960sf_2960p_cg/b_1522e_2960_2960c_2960s_2960sf_2960p_cg_chapter_0101100.html)
