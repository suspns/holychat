"""Loopback-only Phase 1 lab. No credentials, secrets, cryptography or external calls."""
import hashlib
import json
import logging
import re
import sqlite3
import time
from base64 import b64decode, b64encode
from pathlib import Path
from threading import RLock

from flask import Flask, request
from flask_socketio import SocketIO, join_room

from .fixtures import DEVICES, SAMPLES

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / 'contracts/catalog.json').read_text())
ID = re.compile('[a-zA-Z0-9_-]{1,48}')


def number(n, lo=1, hi=2**53-1):
    return type(n) is int and lo <= n <= hi


def valid_id(v):
    return isinstance(v, str) and ID.fullmatch(v)


def error(code):
    return {'ok': False, 'error': code}


def create_lab(clock=time.time):
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = 8192
    io = SocketIO(app, async_mode='threading', max_http_buffer_size=8192,
                  logger=False, engineio_logger=False)
    db = sqlite3.connect(':memory:', check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.executescript((ROOT / 'contracts/schema.sql').read_text())
    lock = RLock()
    peers = {}
    with db:
        for n, dev in enumerate(DEVICES, 1):
            db.execute('INSERT INTO accounts(id,phone_tag,phone_box,phone_key_version,created_at) '
                       'VALUES (?,?,?,1,0)', (dev, bytes([n])*32, b'sample'))
            db.execute("INSERT INTO devices(id,account_id,slot,proof_jkt,status,registered_at) "
                       "VALUES (?,?,1,?,'active',0)", (dev, dev, dev))

    @app.get('/healthz')
    def health():
        return {'status': 'ok', 'mode': 'contract-lab'}

    @app.get('/contracts')
    def contracts():
        return CATALOG

    @io.on('connect')
    def connect(auth=None):
        if type(auth) is not dict or set(auth) != {'demo_device'} or auth['demo_device'] not in DEVICES:
            return False
        with lock:
            peers[request.sid] = auth['demo_device']
            join_room(auth['demo_device'])

    @io.on('disconnect')
    def leave(reason=None):
        with lock:
            peers.pop(request.sid, None)

    def state_event(row):
        info = {k: row[k] for k in ('state', 'version')}
        for dev in (row['caller_device'], row['callee_device']):
            io.emit('call.state', dict(info, call_id=row['id']), to=dev)
        return dict(ok=True, **info)

    def sweep(now):
        with db:
            db.execute('DELETE FROM envelopes WHERE expires_at<=?', (now,))
            expired = db.execute("SELECT id FROM calls WHERE finished_at IS NULL AND expires_at<=?",
                                 (now,)).fetchall()
            db.execute("UPDATE calls SET state=CASE state WHEN 'ringing' THEN 'missed' ELSE 'ended' END,"
                       "finished_at=?,version=version+1 WHERE finished_at IS NULL AND expires_at<=?",
                       (now, now))
        for call in expired:
            state_event(db.execute('SELECT * FROM calls WHERE id=?', (call['id'],)).fetchone())

    def handle(name, fields):
        def register(fn):
            @io.on(name)
            def checked(*args):
                if len(args) != 1 or type(args[0]) is not dict or set(args[0]) != set(fields.split()):
                    return error('invalid')
                with lock:
                    me = peers.get(request.sid)
                    if not me:
                        return error('unauthorized')
                    now = int(clock())
                    sweep(now)
                    return fn(me, args[0], now)
            return checked
        return register

    def wire(row):
        return dict(seq=row['seq'], sender_device=row['sender_device'], client_id=row['client_id'],
                    body=b64encode(row['body']).decode(), expires_at=row['expires_at'])

    @handle('message.send', 'client_id target_device roster_version ttl_s body')
    def send(me, p, now):
        target, cid = p['target_device'], p['client_id']
        if (target not in DEVICES or target == me or not valid_id(cid) or
                not number(p['ttl_s'], 1, 604800) or p['body'] not in SAMPLES):
            return error('invalid')
        if not number(p['roster_version'], 1, 1):
            return error('roster_changed')
        body = b64decode(p['body'], validate=True)
        digest = hashlib.sha256(body).digest()
        with db:
            old = db.execute('SELECT * FROM envelopes WHERE sender_device=? AND client_id=? AND '
                             'target_device=?', (me, cid, target)).fetchone()
            if old:
                if old['body_hash'] != digest or old['expires_at']-old['created_at'] != p['ttl_s']:
                    return error('conflict')
                return dict(ok=True, seq=old['seq'], duplicate=True)
            seq = db.execute('INSERT INTO envelopes(sender_device,client_id,target_device,body_hash,'
                             'body,created_at,expires_at) VALUES (?,?,?,?,?,?,?)',
                             (me, cid, target, digest, body, now, now+p['ttl_s'])).lastrowid
        row = db.execute('SELECT * FROM envelopes WHERE seq=?', (seq,)).fetchone()
        io.emit('message.new', wire(row), to=target)
        return dict(ok=True, seq=seq, duplicate=False)

    @handle('inbox.sync', 'after limit')
    def sync(me, p, now):
        if not number(p['after'], 0) or not number(p['limit'], 1, 50):
            return error('invalid')
        limit = p['limit']
        rows = db.execute('SELECT * FROM envelopes WHERE target_device=? AND seq>? AND acked_at '
                          'IS NULL ORDER BY seq LIMIT ?', (me, p['after'], limit+1)).fetchall()
        items = list(map(wire, rows[:limit]))
        return dict(ok=True, items=items, next_after=items[-1]['seq'] if items else p['after'],
                    more=len(rows)>limit)

    @handle('inbox.ack', 'seq')
    def ack(me, p, now):
        if not number(p['seq']):
            return error('invalid')
        with db:
            n = db.execute('UPDATE envelopes SET body=NULL,acked_at=coalesce(acked_at,?) '
                           'WHERE seq=? AND target_device=?', (now, p['seq'], me)).rowcount
        return dict(ok=True) if n else error('unavailable')

    @handle('call.invite', 'call_id target_device box')
    def invite(me, p, now):
        cid, target = p['call_id'], p['target_device']
        if not valid_id(cid) or target not in DEVICES or target == me or p['box'] not in SAMPLES:
            return error('invalid')
        if db.execute('SELECT 1 FROM calls WHERE id=?', (cid,)).fetchone():
            return error('conflict')
        busy = db.execute('SELECT 1 FROM calls WHERE finished_at IS NULL AND '
                          '(caller_device IN (?,?) OR callee_device IN (?,?))',
                          (me, target, me, target)).fetchone()
        state = 'busy' if busy else 'ringing'
        with db:
            db.execute('INSERT INTO calls(id,caller_device,callee_device,state,created_at,finished_at,'
                       'expires_at) VALUES (?,?,?,?,?,?,?)',
                       (cid, me, target, state, now, now if busy else None, now+30))
        if not busy:
            io.emit('call.ring', dict(call_id=cid, caller_device=me, box=p['box'], version=1,
                                     expires_at=now+30), to=target)
        return dict(ok=True, state=state, version=1)

    @handle('call.action', 'call_id action version')
    def action(me, p, now):
        cid, verb = p['call_id'], p['action']
        if not valid_id(cid) or not number(p['version']) or verb not in ('accept','decline','end'):
            return error('invalid')
        row = db.execute('SELECT * FROM calls WHERE id=? AND (caller_device=? OR callee_device=?)',
                         (cid, me, me)).fetchone()
        if not row:
            return error('unavailable')
        if row['version'] != p['version'] or row['finished_at'] is not None:
            return error('conflict')
        if row['state'] == 'ringing':
            allowed = ('accept','decline') if me == row['callee_device'] else ('end',)
        else:
            allowed = ('end',)
        if verb not in allowed:
            return error('forbidden')
        state = dict(accept='accepted', decline='declined', end='ended')[verb]
        with db:
            db.execute('UPDATE calls SET version=version+1,state=?,accepted_at=?,finished_at=?,'
                       'expires_at=? WHERE id=? AND version=?',
                       (state, now if verb == 'accept' else row['accepted_at'],
                        None if verb == 'accept' else now, now+3600, cid, p['version']))
        return state_event(db.execute('SELECT * FROM calls WHERE id=?', (cid,)).fetchone())

    return app, io, db


if __name__ == '__main__':
    app, io, db = create_lab()
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    print('HolyChat lab at http://127.0.0.1:5055/healthz · samples only', flush=True)
    io.run(app, host='127.0.0.1', port=5055, debug=False,
           allow_unsafe_werkzeug=True, use_reloader=False)
