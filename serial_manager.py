"""Exclusive, bounded serial-console sessions. Never executes host shell commands."""
from __future__ import annotations
import codecs
import glob
import os
import stat
import subprocess
import re
import threading
import time
from pathlib import Path
import serial
from recovery import prompt_hint
from serial.tools import list_ports

BAUDS = (9600, 19200, 38400, 57600, 115200, 230400)
DEVICE = re.compile(r'^/dev/tty(?:USB|ACM|S|AMA)\d+$')
MAX_BUFFER = 2_000_000
MAX_SESSIONS = 8

def port_status(path):
    name = Path(path).name
    try:
        if not stat.S_ISCHR(os.stat(path).st_mode):
            return 'Périphérique non valide'
        consoles = Path('/sys/class/tty/console/active')
        if consoles.exists() and name in consoles.read_text().split():
            return 'Console système Linux'
        if name.startswith('ttyS'):
            uart = Path('/sys/class/tty') / name / 'type'
            if uart.exists() and uart.read_text().strip() == '0':
                return 'UART non détecté'
        if Path('/run/systemd/system').exists() and Path('/usr/bin/systemctl').exists():
            active = subprocess.run(['/usr/bin/systemctl','is-active','--quiet','serial-getty@'+name+'.service'],
                                    timeout=2, capture_output=True)
            if active.returncode == 0:
                return 'Port utilisé par serial-getty'
    except (OSError, subprocess.SubprocessError):
        return 'État du port inconnu'
    return ''

def ports():
    found = {}
    for p in list_ports.comports():
        path = str(Path(p.device).resolve())
        if DEVICE.fullmatch(path):
            found[path] = {"path": path, "description": p.description or path,
                           "hwid": p.hwid or "", "vid": p.vid, "pid": p.pid}
    for pattern in ('/dev/ttyUSB*', '/dev/ttyACM*', '/dev/ttyS*', '/dev/ttyAMA*'):
        for p in glob.glob(pattern):
            if DEVICE.fullmatch(p):
                found.setdefault(p, {"path": p, "description": p, "hwid": "", "vid": None, "pid": None})
    for path, item in found.items():
        name = Path(path).name
        item['kind'] = 'Série native' if name.startswith(('ttyS', 'ttyAMA')) else 'USB'
        if item['description'] in ('n/a', path, ''):
            item['description'] = item['kind']
        uart = Path('/sys/class/tty') / name / 'type'
        try:
            if name.startswith('ttyS') and uart.exists() and uart.read_text().strip() == '0':
                item['description'] = 'UART non détecté'
        except OSError:
            pass
    return sorted(found.values(), key=lambda p: (p['description']=='UART non détecté', p['kind']=='USB', int(re.search(r'\d+$',p['path'])[0])))

def identify(output: str):
    """Hints only; Cisco guided mode needs explicit IOS plus exact Catalyst 2960 model."""
    upper = output.upper()
    if 'CISCO IOS' in upper and re.search(r'\bWS-C2960(?:S|SF|C|PLUS)?-[A-Z0-9-]+\b', upper):
        return "cisco2960"
    for label, terms in (
        ('cisco', ('CISCO IOS', 'CISCO SYSTEMS', 'CATALYST')),
        ('aruba', ('ARUBAOS', 'PROCURVE', 'HP SWITCH', 'ARUBA SWITCH')),
        ('dell', ('POWERCONNECT', 'DELL NETWORKING', 'DELL EMC')),
        ('huawei', ('HUAWEI', 'VRP (R) SOFTWARE')),
        ('juniper', ('JUNOS', 'JUNIPER')),
        ('dlink', ('D-LINK', 'DLINK')),
        ('netgear', ('NETGEAR',)),
        ('tplink', ('TP-LINK', 'JETSTREAM', 'OMADA')),
    ):
        if any(term in upper for term in terms):
            return label
    return 'unknown'

class Console:
    def __init__(self, path, baud, framing='8N1'):
        if DEVICE.fullmatch(path):
            reason = port_status(path)
            if reason: raise ValueError(reason + ' • ' + path)
        self.path, self.baud = path, baud
        self.lock = threading.RLock()
        self.io_lock = threading.Lock()
        self.stopped = threading.Event()
        self.buffer = ''
        self.offset = 0
        self.error = ''
        self.verified_profile = 'unknown'
        self.backup_ok = False
        self.deadline = 0
        self.device_id = None
        self.reset_until = 0
        self.job = ''
        self.decode = codecs.getincrementaldecoder('utf-8')('replace')
        parity = serial.PARITY_NONE if framing == '8N1' else serial.PARITY_EVEN
        self.port = serial.Serial(port=None, baudrate=baud, bytesize=8 if framing == '8N1' else 7,
                                  parity=parity, stopbits=1, timeout=.2, write_timeout=2,
                                  xonxoff=False, rtscts=False, dsrdtr=False, exclusive=True)
        self.port.dtr = False
        self.port.rts = False
        self.port.port = path
        self.port.open()
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self):
        try:
            while not self.stopped.is_set():
                raw = self.port.read(min(max(self.port.in_waiting, 1), 8192))
                if raw:
                    # Remove NUL and non-printing controls, retaining line breaks.
                    chunk = self.decode.decode(raw).replace('\x00', '')
                    with self.lock:
                        self.buffer += chunk
                        if len(self.buffer) > MAX_BUFFER:
                            trim = len(self.buffer) - MAX_BUFFER
                            self.buffer = self.buffer[trim:]
                            self.offset += trim
        except (serial.SerialException, OSError) as exc:
            with self.lock:
                if not self.stopped.is_set():
                    self.error = str(exc)
            self.stopped.set()
        finally:
            try: self.port.close()
            except Exception: pass

    def snapshot(self, cursor=0):
        with self.lock:
            start = max(self.offset, min(cursor, self.offset + len(self.buffer)))
            return {"output": self.buffer[start - self.offset:], "cursor": self.offset + len(self.buffer),
                    "truncated": cursor < self.offset, "error": self.error, "connected": not self.stopped.is_set(),
                    "prompt": prompt_hint(self.buffer), "reset_active": self.reset_until > time.monotonic(),
                    "hint": identify(self.buffer[-30000:]), "profile": self.verified_profile,
                    "backup_ok": self.backup_ok and time.monotonic() < self.deadline, "job": self.job, "path": self.path, "baud": self.baud}

    def write(self, payload):
        if not isinstance(payload, bytes) or len(payload) > 4096:
            raise ValueError('Entrée console invalide (4 Kio max).')
        if self.stopped.is_set():
            raise ValueError('Console déconnectée.')
        if not self.io_lock.acquire(blocking=False):
            raise ValueError('Une opération guidée est en cours.')
        try:
            self.port.write(payload)
            # Any manual input may alter the configuration or identity.
            with self.lock:
                self.backup_ok = False
                self.verified_profile = 'unknown'
        finally:
            self.io_lock.release()

    def _command(self, command, timeout=30):
        """For an already privileged IOS prompt only, no automatic confirmations."""
        start = self.snapshot()['cursor']
        self.port.write(command.encode('ascii') + b'\r')
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.stopped.is_set(): raise ValueError('Console déconnectée.')
            data = self.snapshot(start)
            if data['truncated']: raise ValueError('Sortie trop longue.')
            out = data['output']
            if re.search(r'(?:^|[\r\n])[^\r\n#> ]{1,100}#\s*$', out) and len(out.strip()) > len(command):
                if re.search(r'%\s*(?:Invalid input|Incomplete command|Ambiguous command|Authorization failed)', out, re.I):
                    raise ValueError('Commande refusée par le switch.')
                return out
            if re.search(r'--More--|\[confirm\]|\[yes/no\]|[Pp]assword:', out):
                raise ValueError('Le switch attend une action manuelle. Aucune confirmation envoyée.')
            time.sleep(.1)
        raise ValueError('Prompt IOS non retrouvé avant expiration. Vérifie la console.')

    def cisco_backup(self, save):
        if not self.io_lock.acquire(blocking=False): raise ValueError('Opération déjà en cours.')
        try:
            with self.lock:
                self.reset_until = 0
                self.job = 'Identification et sauvegarde Cisco'
                self.backup_ok = False
                self.verified_profile = 'unknown'
            tail = self.snapshot()['output'][-3000:]
            if not re.search(r'(?:^|[\r\n])[^\r\n#> ]{1,100}#\s*$', tail) or re.search(r'\([^)]*config[^)]*\)#\s*$', tail):
                raise ValueError('Place-toi au prompt privilégié EXEC (Switch#), hors configuration.')
            self._command('terminal length 0')
            version = self._command('show version')
            if identify(version) != 'cisco2960':
                raise ValueError('Catalyst 2960 IOS non identifié. Utilise le mode manuel.')
            running = self._command('show running-config', 45)
            startup = self._command('show startup-config', 45)
            if 'Current configuration' not in running or not re.search(r'(?:^|[\r\n])end\s*(?:[\r\n]|$)', running):
                raise ValueError('Configuration active incomplète ; nettoyage bloqué.')
            if not (re.search(r'(?:^|[\r\n])end\s*(?:[\r\n]|$)', startup) or re.search(r'not present|not found|non-volatile configuration memory is not present', startup, re.I)):
                raise ValueError('Configuration de démarrage incomplète ; nettoyage bloqué.')
            vlans = self._command('show vlan brief')
            if not re.search(r'VLAN\s+Name\s+Status', vlans, re.I):
                raise ValueError('Inventaire des VLAN incomplet. Nettoyage bloqué.')
            result = save('cisco2960', version + '\n\n=== RUNNING ===\n' + running + '\n\n=== STARTUP ===\n' + startup + '\n\n=== VLAN (inventaire) ===\n' + vlans)
            with self.lock:
                self.verified_profile = 'cisco2960'
                self.backup_ok = bool(self._device_id(version))
                self.deadline = time.monotonic() + 180
                self.saved_cursor = self.offset + len(self.buffer)
                self.device_id = self._device_id(version)
            return result
        finally:
            with self.lock: self.job = ''
            self.io_lock.release()

    @staticmethod
    def _device_id(version):
        match = re.search(r'(?:Processor board ID|System serial number\s*:)\s+([A-Za-z0-9-]{5,})', version, re.I)
        return match.group(1).upper() if match else None

    def reset_step(self, action, confirmation):
        """One irreversible operation per explicit approval. Never reply to device prompts."""
        phrases = {'erase': 'EFFACER', 'vlan': 'VLAN', 'reload': 'REDEMARRER'}
        if action not in phrases or confirmation != phrases[action] + ' ' + self.path:
            raise ValueError('Confirmation incorrecte.')
        if not self.io_lock.acquire(blocking=False):
            raise ValueError('Opération déjà en cours.')
        try:
            with self.lock:
                if self.stopped.is_set() or not self.device_id:
                    raise ValueError('Identification et sauvegarde Cisco requises.')
                if action == 'erase':
                    if (not self.backup_ok or self.verified_profile != 'cisco2960' or
                            time.monotonic() >= self.deadline or self.saved_cursor != self.offset + len(self.buffer)):
                        raise ValueError('Sauvegarde expirée ou console modifiée. Recommence la sauvegarde.')
                    self.backup_ok = False
                    self.verified_profile = 'unknown'
                    self.reset_until = 0
                elif self.reset_until <= time.monotonic():
                    raise ValueError('Séquence de nettoyage absente ou expirée.')
                if not re.search(r'(?:^|[\r\n])[\w.-]+#\s*$', self.buffer[-512:]):
                    raise ValueError('Retourne au prompt EXEC privilégié avant de poursuivre.')
                self.job = 'Vérification du switch'
            version = self._command('show version')
            if identify(version) != 'cisco2960' or self._device_id(version) != self.device_id:
                self.reset_until = 0
                raise ValueError('Identité du switch modifiée. Action bloquée.')
            if action == 'erase':
                self.port.write(b'erase startup-config\r')
                self.reset_until = time.monotonic() + 600
                return 'Commande envoyée. Lis la demande sur le switch et vérifie le résultat avant la suite.'
            if not re.search(r'\bWS-C2960-[A-Z0-9-]+\b',version,re.I):
                raise ValueError('VLAN et redémarrage guidés réservés au 2960 classique autonome.')
            startup = self._command('show startup-config')
            if not re.search(r'startup-config is not present|non-volatile configuration memory is not present', startup, re.I):
                raise ValueError('Absence de configuration de démarrage non confirmée. Arrêt.')
            listing = self._command('dir flash:vlan.dat')
            missing = re.search(r'No such file or directory|File not found', listing, re.I)
            exists = re.search(r'^\s*\d+\s+-[rwx-]+\s+\d+\s+[^\r\n]*\bvlan\.dat\s*$',listing,re.M|re.I)
            if action == 'vlan':
                if missing and not exists:
                    return 'Aucun fichier flash:vlan.dat. Le redémarrage peut être demandé.'
                if not exists or missing:
                    raise ValueError('Fichier VLAN non identifié avec certitude. Aucune suppression.')
                self.port.write(b'delete flash:vlan.dat\r')
                return 'Vérifie que la cible est uniquement vlan.dat avant de répondre sur la console.'
            if not missing or exists:
                raise ValueError('La disparition de flash:vlan.dat n’est pas confirmée.')
            self.reset_until = 0
            self.port.write(b'reload\r')
            return 'Redémarrage demandé. Ne sauvegarde pas la configuration active si tu veux la remise à zéro.'
        finally:
            with self.lock: self.job = ''
            self.io_lock.release()

    def erase_startup(self, confirmation):
        return self.reset_step('erase', confirmation)

    def close(self):
        self.stopped.set()
        self.thread.join(timeout=3)
        if self.port.is_open: self.port.close()

class Manager:
    def __init__(self):
        self.lock = threading.RLock()
        self.sessions = {}

    def open(self, path, baud, framing):
        if not isinstance(path, str) or path not in {p['path'] for p in ports()}:
            raise ValueError('Port série non disponible.')
        if type(baud) is not int or baud not in BAUDS or framing not in ('8N1', '7E1'):
            raise ValueError('Paramètres série non pris en charge.')
        with self.lock:
            if path in self.sessions: raise ValueError('Port déjà ouvert. Déconnecte-le avant de le reconfigurer.')
            if len(self.sessions) >= MAX_SESSIONS: raise ValueError('Limite de consoles atteinte.')
            self.sessions[path] = Console(path, baud, framing)
            return self.sessions[path]

    def get(self, path):
        with self.lock:
            try: return self.sessions[path]
            except (KeyError, TypeError): raise ValueError('Console non ouverte.')

    def close(self, path):
        with self.lock:
            con = self.get(path)
            if not con.io_lock.acquire(blocking=False): raise ValueError('Opération en cours.')
            try:
                con.close()
                del self.sessions[path]
            finally:
                con.io_lock.release()

    def list(self):
        with self.lock:
            return [dict(path=p, baud=c.baud, connected=not c.stopped.is_set(), job=c.job)
                    for p, c in self.sessions.items()]
