import sqlite3
import unittest
from lab.server import create_lab
from lab.fixtures import packet, invitation, SAMPLES, DEVICES


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.app, self.io, self.db = create_lab(lambda: self.now)
        self.addCleanup(self.db.close)
        self.a, self.b, self.c = [self.login(dev) for dev in DEVICES]

    def login(self, dev):
        client = self.io.test_client(self.app, auth={'demo_device':dev})
        self.addCleanup(lambda: client.disconnect() if client.is_connected() else None)
        return client

    def emit(self, client, event, data):
        return client.emit(event, data, callback=True)

    def send(self, **changes):
        return self.emit(self.a, 'message.send', dict(packet(), **changes))

    def sync(self, client, after=0, limit=50):
        return self.emit(client, 'inbox.sync', dict(after=after, limit=limit))

    def act(self, client, action, version=1):
        return self.emit(client, 'call.action', dict(call_id='demo-call', version=version, action=action))

    def invite(self):
        return self.emit(self.a, 'call.invite', invitation())

    def test_catalog_and_health(self):
        h = self.app.test_client()
        self.assertEqual(h.get('/healthz').json, dict(status='ok',mode='contract-lab'))
        cat = h.get('/contracts').json
        self.assertEqual(len({(r['method'],r['path']) for r in cat['rest']}),35)
        names = {e['event'] for e in cat['socket']}
        self.assertTrue(set(self.io.server.handlers['/']).issubset(names))
        self.assertEqual(h.post('/v1/auth/otp').status_code,404)

    def test_no_unrecognized_demo_device(self):
        self.assertFalse(self.login('somebody').is_connected())
        self.assertFalse(self.io.test_client(self.app).is_connected())

    def test_schema(self):
        self.assertEqual(self.db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        self.assertEqual(self.db.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.assertEqual(self.db.execute('PRAGMA foreign_keys').fetchone()[0],1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO blocks VALUES ('dev-a','dev-a',1)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO blocks VALUES ('dev-a','ghost',1)")

    def test_refresh_constraint(self):
        self.db.execute("INSERT INTO sessions VALUES ('s','dev-a',1,100,NULL)")
        self.db.execute("INSERT INTO refresh_tokens VALUES (X'01','s',0,100,NULL)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO refresh_tokens VALUES (X'02','s',1,100,NULL)")
        self.db.execute("UPDATE refresh_tokens SET used_at=10")
        self.db.execute("INSERT INTO refresh_tokens VALUES (X'02','s',1,100,NULL)")

    def test_prekey_constraints(self):
        self.db.execute("INSERT INTO device_identities VALUES ('dev-a',1,X'01','test',1)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO prekeys VALUES ('dev-a','signed',1,X'11',NULL,99,NULL)")
        self.db.execute("INSERT INTO prekeys VALUES ('dev-a','one_time',1,X'11',NULL,99,NULL)")
        claim = "UPDATE prekeys SET claimed_at=10 WHERE device_id='dev-a' AND key_id=1 AND claimed_at IS NULL"
        self.assertEqual(self.db.execute(claim).rowcount,1)
        self.assertEqual(self.db.execute(claim).rowcount,0)

    def test_bad_payloads(self):
        for bad in [dict(text='no'),dict(sender_device='dev-c'),dict(body='aGVsbG8='),
                    dict(ttl_s=True),dict(ttl_s=604801),dict(target_device='dev-a'),
                    dict(client_id=[]),dict(roster_version=2)]:
            self.assertFalse(self.send(**bad)['ok'])
        self.assertFalse(self.sync(self.b,limit=51)['ok'])
        self.assertEqual(self.sync(self.b)['items'],[])

    def test_offline_retry_and_reconnect(self):
        self.b.disconnect()
        seq = self.send()['seq']
        self.assertEqual(self.send(),dict(ok=True,seq=seq,duplicate=True))
        self.assertEqual(self.send(body=SAMPLES[1])['error'],'conflict')
        self.b = self.login('dev-b')
        self.assertEqual([m['seq'] for m in self.sync(self.b)['items']],[seq])

    def test_target_only_and_ack(self):
        seq = self.send()['seq']
        self.assertEqual(self.b.get_received()[0]['name'],'message.new')
        self.assertEqual(self.c.get_received(),[])
        self.assertEqual(self.sync(self.c)['items'],[])
        for stranger in (self.a,self.c):
            self.assertFalse(self.emit(stranger,'inbox.ack',dict(seq=seq))['ok'])
        for _ in range(2):
            self.assertTrue(self.emit(self.b,'inbox.ack',dict(seq=seq))['ok'])
        self.assertIsNone(self.db.execute('SELECT body FROM envelopes').fetchone()[0])
        self.assertTrue(self.send()['duplicate'])
        self.assertFalse(self.sync(self.b)['items'])

    def test_page_and_expiry(self):
        for n in range(3):
            self.send(client_id=str(n),ttl_s=10)
        first = self.sync(self.b,limit=2)
        self.assertTrue(first['more'])
        last = self.sync(self.b,after=first['next_after'])
        self.assertFalse(last['more'])
        self.assertEqual(last['items'][0]['client_id'],'2')
        self.now += 10
        self.assertEqual(self.sync(self.b)['items'],[])

    def test_accept_end_and_conflicts(self):
        self.assertEqual(self.invite()['state'],'ringing')
        self.assertEqual(self.b.get_received()[0]['name'],'call.ring')
        self.assertFalse(self.act(self.a,'accept')['ok'])
        self.assertFalse(self.act(self.c,'accept')['ok'])
        self.assertEqual(self.act(self.b,'accept')['state'],'accepted')
        self.assertEqual(self.act(self.a,'end')['error'],'conflict')
        self.assertEqual(self.act(self.a,'end',2)['state'],'ended')
        self.assertFalse(self.act(self.b,'accept',3)['ok'])
        self.assertEqual(self.c.get_received(),[])

    def test_busy_and_decline(self):
        self.invite()
        other = dict(invitation(),call_id='next',target_device='dev-a')
        self.assertEqual(self.emit(self.c,'call.invite',other)['state'],'busy')
        self.assertEqual(self.act(self.b,'decline')['state'],'declined')

    def test_missed(self):
        self.invite()
        self.now += 30
        self.assertFalse(self.act(self.b,'accept')['ok'])
        self.assertEqual(self.db.execute('SELECT state FROM calls').fetchone()[0],'missed')


if __name__ == '__main__':
    unittest.main()
