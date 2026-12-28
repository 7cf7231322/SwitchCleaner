"""SwitchCleaner web service. Listen only on loopback; deploy behind Access for remote use."""
import functools
import getpass
import hmac
import json
import logging
import os
import secrets
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from threading import Lock
from flask import Flask, abort, jsonify, render_template, request, session, send_from_directory, redirect, url_for
from werkzeug.security import generate_password_hash, check_password_hash
from serial_manager import Manager, ports, BAUDS
import serial
from waitress import serve
from recovery import HELP

DATA = Path(os.environ.get('SWITCHCLEANER_DATA', '/var/lib/switchcleaner'))
CONFIG = Path(os.environ.get('SWITCHCLEANER_CONFIG', '/etc/switchcleaner/auth.json'))
os.umask(0o077)

def make_auth():
    password = getpass.getpass('Mot de passe administrateur (12 caractères min.) : ')
    if len(password) < 12 or password != getpass.getpass('Confirmer : '):
        raise SystemExit('Mot de passe trop court ou confirmation incorrecte.')
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    temp = CONFIG.with_suffix('.tmp')
    temp.write_text(json.dumps({'password_hash': generate_password_hash(password), 'secret': secrets.token_hex(32)}))
    os.chmod(temp, 0o640)
    temp.replace(CONFIG)
    print('Identifiants configurés ; les anciennes sessions sont invalidées.')

def create_app(auth=None, manager=None, data_dir=DATA):
    if auth is None: auth = json.loads(CONFIG.read_text())
    app = Flask(__name__)
    app.secret_key = auth['secret']
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Strict',
                      SESSION_COOKIE_SECURE=os.environ.get('SWITCHCLEANER_SECURE_COOKIE', '0') == '1',
                      PERMANENT_SESSION_LIFETIME=timedelta(hours=4), MAX_CONTENT_LENGTH=16384)
    manager = manager or Manager()
    data_dir = Path(data_dir)
    backups = data_dir / 'backups'
    backups.mkdir(parents=True, exist_ok=True, mode=0o700)
    log = logging.getLogger('switchcleaner')
    login_lock, failures = Lock(), []

    def csrf():
        if 'csrf' not in session: session['csrf'] = secrets.token_hex(32)
        return session['csrf']

    from flask.sessions import SecureCookieSessionInterface
    class CookiePolicy(SecureCookieSessionInterface):
        def get_cookie_secure(self, app):
            return super().get_cookie_secure(app) or request.is_secure or request.headers.get('X-Forwarded-Proto') == 'https'
    app.session_interface = CookiePolicy()

    @app.after_request
    def headers(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        return response

    def protected(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            if not session.get('logged'):
                if request.path.startswith('/api/'): abort(401)
                return redirect(url_for('login'))
            if request.method != 'GET':
                token = request.headers.get('X-CSRF-Token', '')
                if not token.isascii() or not hmac.compare_digest(token, session.get('csrf', '') or 'missing'): abort(403)
                if not request.is_json: abort(415)
            return func(*args, **kwargs)
        return wrapper

    def payload():
        data = request.get_json()
        if not isinstance(data, dict): raise ValueError('Objet JSON attendu.')
        return data

    def audit(action, path=''):
        log.info('%s %s', action, path)  # commands, prompts and credentials are never logged

    def save(kind, content):
        name = f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{kind}-{secrets.token_hex(3)}.txt"
        with (backups / name).open('x', encoding='utf-8') as f: f.write(content)
        audit('backup_created', name)
        return name

    @app.get('/login')
    def login():
        return render_template('login.html', csrf=csrf(), error='')

    @app.post('/login')
    def login_post():
        if not request.form.get('csrf','').isascii() or not hmac.compare_digest(request.form.get('csrf', ''), session.get('csrf', '') or 'missing'): abort(403)
        with login_lock:
            now = time.monotonic()
            failures[:] = [x for x in failures if now-x < 60]
            if len(failures) >= 5:
                return render_template('login.html', csrf=csrf(), error='Trop de tentatives. Réessaie dans une minute.'), 429
            password = request.form.get('password', '')
            if len(password) > 1024 or not check_password_hash(auth['password_hash'], password):
                failures.append(now)
                audit('login_failed')
                return render_template('login.html', csrf=csrf(), error='Mot de passe incorrect.'), 401
            failures.clear()
        session.clear()
        session.permanent = True
        session['logged'] = True
        csrf()
        audit('login_ok')
        return redirect(url_for('index'))

    @app.get('/')
    @protected
    def index():
        return render_template('index.html', csrf=csrf(), bauds=BAUDS, recovery=HELP)

    @app.post('/api/logout')
    @protected
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.get('/api/state')
    @protected
    def state():
        return jsonify(ports=ports(), consoles=manager.list(), backups=sorted(
            (p.name for p in backups.glob('*.txt') if p.is_file()), reverse=True))

    @app.post('/api/connect')
    @protected
    def connect():
        p = payload()
        con = manager.open(p.get('path'), p.get('baud'), p.get('framing', '8N1'))
        audit('connected', con.path)
        return jsonify(ok=True)

    @app.post('/api/disconnect')
    @protected
    def disconnect():
        path = payload().get('path')
        manager.close(path)
        audit('disconnected', path)
        return jsonify(ok=True)

    @app.get('/api/output')
    @protected
    def output():
        con = manager.get(request.args.get('path'))
        return jsonify(con.snapshot(max(0, request.args.get('cursor', 0, type=int))))

    @app.post('/api/send')
    @protected
    def send():
        p = payload()
        con = manager.get(p.get('path'))
        value = p.get('text')
        if not isinstance(value, str): raise ValueError('Texte requis.')
        con.write(value.encode('utf-8'))
        return jsonify(ok=True)

    @app.post('/api/capture')
    @protected
    def capture():
        con = manager.get(payload().get('path'))
        data = con.snapshot()
        if not data['output']: raise ValueError('Aucune sortie à enregistrer.')
        prefix = '[Capture console partielle : tampon tronqué]\n' if data['truncated'] else '[Capture console : non vérifiée]\n'
        return jsonify(file=save('console', prefix + data['output']))

    @app.post('/api/cisco-backup')
    @protected
    def cisco_backup():
        con = manager.get(payload().get('path'))
        return jsonify(file=con.cisco_backup(save))

    @app.post('/api/erase')
    @protected
    def erase():
        p = payload()
        con = manager.get(p.get('path'))
        action = p.get('action', 'erase')
        if action not in ('erase','vlan','reload'): abort(400)
        message = con.reset_step(action,p.get('confirmation'))
        audit('reset_step_' + action, con.path)
        return jsonify(ok=True, message=message)

    @app.get('/api/backups/<name>')
    @protected
    def download(name):
        if not name.endswith('.txt') or not (backups / name).is_file(): abort(404)
        return send_from_directory(backups, name, as_attachment=True)

    @app.errorhandler(ValueError)
    @app.errorhandler(serial.SerialException)
    @app.errorhandler(OSError)
    def operation_error(exc):
        return jsonify(error=str(exc)), 400

    return app

if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'set-password':
        make_auth()
    else:
        logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
        serve(create_app(), host='127.0.0.1', port=8765, threads=12, channel_timeout=180, trusted_proxy='127.0.0.1', trusted_proxy_headers={'x-forwarded-proto'})
