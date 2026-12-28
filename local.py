"""Clients locaux. Les ports sont exclusifs avec le service web."""
import os
import sys
import time
import re
import threading
from pathlib import Path
from datetime import datetime
import serial
from recovery import HELP
from serial_manager import Console, ports, BAUDS, port_status

def select_port():
    available = ports()
    if not available:
        raise ValueError('Aucun port. Vérifie le câble avec sudo switchcleaner drivers.')
    for i, p in enumerate(available, 1):
        print(i, p['path'], p['description'])
    idx = int(input('Numéro du port : '))
    if not 1 <= idx <= len(available):
        raise ValueError('Numéro de port invalide.')
    return available[idx-1]['path']

def detect(path):
    reason = port_status(path)
    if reason: raise ValueError(reason)
    print("Écoute passive, 2 s par vitesse. Le switch doit émettre du texte.")
    with serial.Serial(path, 9600, timeout=.2, exclusive=True) as dev:
        for baud in (9600, 115200, 19200, 38400, 57600, 230400):
            dev.baudrate = baud
            dev.reset_input_buffer()
            end = time.monotonic() + 2
            data = bytearray()
            while time.monotonic() < end and len(data) < 1024:
                data.extend(dev.read(128))
            if len(data) >= 12 and sum(x in (9,10,13) or 32 <= x <= 126 for x in data) / len(data) > .95:
                print('Vitesse probable', baud, 'bauds')
                return baud
    print('Vitesse indéterminée.')
    return None

def save(label, content):
    path = Path.home() / ('switchcleaner-' + label + datetime.now().strftime('-%Y%m%d-%H%M%S-%f.txt'))
    with path.open('x') as out:
        out.write(content)
    return str(path)

def clean(text):
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]', '', text)

def cli(path, baud):
    if baud not in BAUDS:
        raise ValueError('Vitesse invalide.')
    con = Console(path, baud)
    def reader():
        cursor = 0
        while not con.stopped.wait(.15):
            info = con.snapshot(cursor)
            cursor = info['cursor']
            if info['output']:
                print(clean(info['output']), end='', flush=True)
    threading.Thread(target=reader, daemon=True).start()
    try:
        print('Mode ligne. /fin /capture /secret /espace /ctrlc /backup /effacer /vlan /redemarrer /aide')
        while not con.stopped.is_set():
            line = input()
            try:
                if line == '/fin': break
                elif line == '/capture': print(save('console', con.snapshot()['output']))
                elif line == '/secret':
                    import getpass
                    con.write((getpass.getpass('Secret : ')+'\r').encode())
                elif line == '/backup': print(con.cisco_backup(save))
                elif line == '/effacer':
                    con.erase_startup(input('Effacement irréversible. Tape EFFACER ' + path + ' : '))
                elif line == '/aide': print(HELP)
                elif line in ('/vlan','/redemarrer'):
                    action, phrase = ('vlan','VLAN') if line == '/vlan' else ('reload','REDEMARRER')
                    print(con.reset_step(action,input('Tape ' + phrase + ' ' + path + ' : ')))
                elif line == '/espace': con.write(b' ')
                elif line == '/ctrlc': con.write(b'\x03')
                else: con.write((line + '\r').encode())
            except ValueError as exc:
                print(exc)
    finally:
        con.close()

def gui():
    import tkinter as tk
    from tkinter import ttk, messagebox, scrolledtext
    root = tk.Tk()
    root.title('SwitchCleaner · Console locale')
    root.geometry('900x580')
    root.minsize(580, 340)
    top = ttk.Frame(root, padding=10)
    top.pack(fill='x')
    port = ttk.Combobox(top, state='readonly', width=19)
    port.pack(side='left')
    baud = ttk.Combobox(top, values=BAUDS, state='readonly', width=9)
    baud.current(0)
    baud.pack(side='left', padx=6)
    display = scrolledtext.ScrolledText(root, bg='#0b131c', fg='#9de9ca', font=('Monospace',10), state='disabled')
    display.pack(fill='both', expand=True, padx=10)
    bottom = ttk.Frame(root, padding=10)
    bottom.pack(fill='x')
    entry = ttk.Entry(bottom)
    entry.pack(side='left', expand=True, fill='x')
    status = tk.StringVar(value='Port fermé')
    ttk.Label(root, textvariable=status).pack(anchor='w', padx=10, pady=5)
    con, cursor = None, 0
    def refresh():
        port['values'] = [p['path'] for p in ports()]
        if port['values']: port.current(0)
    def toggle():
        nonlocal con, cursor
        if con:
            con.close()
            con = None
            button.configure(text='Connecter')
            status.set('Port fermé')
            return
        try:
            if port.get() not in [p['path'] for p in ports()]: raise ValueError('Sélectionne un port série.')
            con = Console(port.get(), int(baud.get()))
            cursor = 0
            display.configure(state='normal')
            display.delete('1.0','end')
            display.configure(state='disabled')
            button.configure(text='Fermer')
            entry.focus_set()
        except (ValueError, OSError) as exc: messagebox.showerror('Console', str(exc))
    def write(data=None):
        if not con: return
        try:
            con.write(data if data is not None else (entry.get()+'\r').encode())
            if data is None: entry.delete(0, 'end')
        except (ValueError, OSError) as exc: messagebox.showerror('Console', str(exc))
    def poll():
        nonlocal cursor
        if con:
            info = con.snapshot(cursor)
            cursor = info['cursor']
            status.set(info['error'] or f"{con.path} • {con.baud} bauds • {info['hint']}")
            if info['output']:
                display.configure(state='normal')
                display.insert('end', clean(info['output']))
                display.delete('1.0', 'end-500000c')
                display.see('end')
                display.configure(state='disabled')
        root.after(200, poll)
    ttk.Button(bottom, text='Guide', command=lambda: messagebox.showinfo('Récupération',HELP)).pack(side='left')
    refresh()
    ttk.Button(top, text='Actualiser', command=refresh).pack(side='left')
    button = ttk.Button(top, text='Connecter', command=toggle)
    button.pack(side='left', padx=5)
    ttk.Button(top, text='Capture', command=lambda: con and messagebox.showinfo('Capture',save('console',con.snapshot()['output']))).pack(side='left')
    ttk.Button(bottom, text='Envoyer', command=write).pack(side='left')
    ttk.Button(bottom, text='Espace', command=lambda: write(b' ')).pack(side='left')
    ttk.Button(bottom, text='Ctrl+C', command=lambda: write(b'\x03')).pack(side='left')
    secret = tk.BooleanVar()
    ttk.Checkbutton(bottom, text='Masquer', variable=secret, command=lambda: entry.configure(show='*' if secret.get() else '')).pack(side='left')
    entry.bind('<Return>', lambda e: write())
    root.protocol('WM_DELETE_WINDOW', lambda: (con and con.close(), root.destroy()))
    poll()
    root.mainloop()

if __name__ == '__main__':
    os.umask(0o077)
    try:
        mode = sys.argv[1] if len(sys.argv)>1 else 'menu'
        if mode == 'menu':
            print('1. Terminal série   2. Détection de vitesse   3. Ports   4. Interface graphique')
            mode = {'1':'cli','2':'auto','3':'ports','4':'gui'}.get(input('Choix : '))
        if mode == 'guide': print(HELP)
        if mode == 'gui': gui()
        if mode == 'ports':
            for item in ports(): print(item['path'], item['description'], item['hwid'])
        if mode == 'auto': detect(select_port())
        if mode == 'cli': cli(select_port(), int(input('Bauds [9600] : ') or '9600'))
    except (ValueError, OSError, KeyboardInterrupt, EOFError) as exc:
        sys.exit(str(exc) or 'Console fermée.')
