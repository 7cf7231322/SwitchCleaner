"""Guidance only. This module does not open a serial port."""
import re

CISCO_DOC = 'https://www.cisco.com/c/en/us/td/docs/switches/lan/catalyst2960/software/release/15-2_2_e/command/reference/cr_2960/bootldr.pdf'
HELP = """Mot de passe inconnu • Maintenance sur site
Identifie la référence exacte sur l’étiquette. Isole le switch du réseau et prévois une coupure.
Garde la console ouverte et observe le démarrage. N’accepte aucune suppression si tu dois conserver des données.
Pour les seuls Cisco Catalyst 2960, 2960-S, 2960-SF et 2960-Plus couverts par le manuel Cisco IOS 15.2(2)E :
1. Raccorde la console à 9600 bauds, 8N1. Vérifie la référence avant toute manipulation physique.
2. Sur un switch autonome hors production, coupe son alimentation. Maintiens le bouton MODE en remettant le switch sous tension.
3. Relâche MODE une à deux secondes après l’extinction du voyant au-dessus du port 1X, si la façade correspond au manuel.
4. Le prompt switch: indique le chargeur de démarrage. Un avertissement de perte de configuration peut apparaître.
Si une remise à zéro est proposée, lis tout l’avertissement. Sans accès administrateur, la sauvegarde peut être impossible.
Si le modèle ou le message diffère, arrête et consulte la procédure de remise à zéro de sa référence exacte.
Le programme n’envoie rien au chargeur de démarrage. Ne formate jamais la mémoire flash.
Manuel Cisco • """ + CISCO_DOC

def prompt_hint(text):
    tail = text[-512:].strip()
    if re.search(r'(?:^|[\r\n])switch:\s*$', tail, re.I):
        return 'Chargeur Cisco probable (switch:). Aucune commande automatique.'
    if re.search(r'(?:password|mot de passe|login|username)\s*:\s*$', tail, re.I):
        return 'Authentification demandée. Utilise tes identifiants ou ouvre le guide de récupération.'
    if re.search(r'(?:bootrom|bootloader|u-boot|boot menu|rommon)[^\r\n]*$',tail,re.I):
        return 'Menu de démarrage possible. Vérifie le manuel de ce modèle.'
    return ''
