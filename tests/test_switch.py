import os
import pty
import select
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from werkzeug.security import generate_password_hash
from app import create_app
from serial_manager import Console, Manager, identify

class Web(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.client = create_app(dict(secret=os.urandom(32), password_hash=generate_password_hash('local-test-only')), data_dir=tmp.name).test_client()

    def login(self):
        self.client.get('/login')
        with self.client.session_transaction() as s: csrf = s['csrf']
        r = self.client.post('/login',data=dict(csrf=csrf,password='local-test-only'))
        self.assertEqual(r.status_code,302)
        with self.client.session_transaction() as s: self.h = {'X-CSRF-Token':s['csrf']}

    def test_auth(self):
        self.assertEqual(self.client.get('/api/state').status_code,401)
        self.assertEqual(self.client.post('/api/erase',json={}).status_code,401)
        self.login()
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertEqual(self.client.get('/api/state').status_code,200)
        self.assertEqual(self.client.post('/api/erase',json={}).status_code,403)
        self.assertEqual(self.client.post('/api/connect',json={'path':'/etc/passwd','baud':9600},headers=self.h).status_code,400)
        self.assertEqual(self.client.post('/api/logout',json={},headers=self.h).status_code,200)
        self.assertEqual(self.client.get('/api/state').status_code,401)

    def test_tunnel_cookie(self):
        r = self.client.get('/login',headers={'X-Forwarded-Proto':'https'})
        self.assertIn('Secure',r.headers['Set-Cookie'])

    def test_profile(self):
        self.assertEqual(identify('Cisco IOS WS-C2960X-24TS-L'), 'cisco')
        self.assertEqual(identify('WS-C2960-24TT-L'), 'unknown')
        self.assertEqual(identify('Cisco IOS WS-C2960-24TT-L'), 'cisco2960')

class Wire(unittest.TestCase):
    def setUp(self):
        master,slave = pty.openpty()
        self.addCleanup(os.close,master)
        self.addCleanup(os.close,slave)
        self.path = os.ttyname(slave)
        self.c = Console(self.path,9600)
        self.addCleanup(self.c.close)
        self.master = master
        self.commands = []
        self.board = 'TEST1234'
        self.stop = threading.Event()
        def run():
            buf = b''
            while not self.stop.is_set():
                if select.select([master],[],[],.05)[0]:
                    buf += os.read(master,4096)
                    while b'\r' in buf:
                        line,buf = buf.split(b'\r',1)
                        self.commands.append(line)
                        reply = {b'show vlan brief':b'VLAN Name                             Status    Ports',
                                 b'dir flash:vlan.dat':(b'%Error opening flash:vlan.dat (No such file or directory)' if b'delete flash:vlan.dat' in self.commands else b'  20  -rwx  1078 Jan 01 2026 vlan.dat'),
                                 b'show version':b'Cisco IOS WS-C2960-24TT-L\r\nProcessor board ID '+self.board.encode(),
                                 b'show running-config':b'Current configuration\r\nhostname Lab\r\nend',
                                 b'show startup-config':b'startup-config is not present' if b'erase startup-config' in self.commands else b'Using 100 bytes\r\nhostname Lab\r\nend'}.get(line,b'')
                        os.write(master,line+b'\r\n'+reply+b'\r\nLab#')
        self.worker = threading.Thread(target=run, daemon=True)
        self.worker.start()
        self.addCleanup(self.worker.join,1)
        self.addCleanup(self.stop.set)
        os.write(master,b'\r\nLab#')
        time.sleep(.15)

    def test_block_without_backup(self):
        with self.assertRaises(ValueError): self.c.erase_startup('EFFACER '+self.path)
        self.assertEqual(self.commands,[])

    def test_guided(self):
        self.c.cisco_backup(lambda label,data:self.assertIn('hostname Lab',data))
        with self.assertRaises(ValueError): self.c.erase_startup('ok')
        self.c.erase_startup('EFFACER '+self.path)
        time.sleep(.1)
        self.assertEqual(self.commands[-1],b'erase startup-config')
        with self.assertRaises(ValueError): self.c.erase_startup('EFFACER '+self.path)

    def test_full_reset(self):
        self.c.cisco_backup(lambda *_:None)
        self.c.erase_startup('EFFACER '+self.path)
        time.sleep(.2)
        with self.assertRaises(ValueError): self.c.reset_step('reload','REDEMARRER '+self.path)
        self.assertNotIn(b'reload',self.commands)
        self.c.reset_step('vlan','VLAN '+self.path)
        time.sleep(.2)
        self.c.reset_step('reload','REDEMARRER '+self.path)
        time.sleep(.2)
        self.assertEqual(self.commands[-1],b'reload')
        self.assertEqual([cmd for cmd in self.commands if cmd.startswith(b'delete')],[b'delete flash:vlan.dat'])

    def test_changed_device(self):
        self.c.cisco_backup(lambda *_:None)
        self.board = 'OTHER987'
        with self.assertRaises(ValueError): self.c.erase_startup('EFFACER '+self.path)
        self.assertNotIn(b'erase startup-config',self.commands)

    def test_manual_invalidates(self):
        self.c.cisco_backup(lambda *_:None)
        self.c.write(b'show version\r')
        with self.assertRaises(ValueError): self.c.erase_startup('EFFACER '+self.path)

class NativePorts(unittest.TestCase):
    def test_native_first(self):
        from serial_manager import ports
        with patch('serial_manager.list_ports.comports',return_value=[]), patch('serial_manager.glob.glob',side_effect=[['/dev/ttyUSB0'],[],['/dev/ttyS1','/dev/ttyS0'],[]]), patch('serial_manager.Path.exists',return_value=False):
            self.assertEqual([i['path'] for i in ports()],['/dev/ttyS0','/dev/ttyS1','/dev/ttyUSB0'])

class Recovery(unittest.TestCase):
    def test_prompts(self):
        from recovery import prompt_hint
        self.assertIn('Authentification', prompt_hint('Password: '))
        self.assertIn('Chargeur', prompt_hint('booting...\r\nswitch: '))
        self.assertEqual(prompt_hint('Switch#'), '')
