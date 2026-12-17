"""Exercise real Engine.IO polling and Socket.IO callbacks over loopback."""
import uuid
import socketio
from .fixtures import packet, invitation

a, b = (socketio.Client(reconnection=False) for _ in range(2))


def login(client, name):
    client.connect('http://127.0.0.1:5055', auth={'demo_device': name}, transports=['polling'])


def invoke(client, event, data):
    result = client.call(event, data, timeout=5)
    if result.get('ok') is not True:
        raise RuntimeError((event, result))
    return result


def check(flag, label):
    if not flag:
        raise RuntimeError(label)
    print('PASS', label)


def main():
    login(a, 'dev-a')
    msg = dict(packet(), client_id=uuid.uuid4().hex)
    sent = invoke(a, 'message.send', msg)
    retry = invoke(a, 'message.send', msg)
    check(retry['duplicate'] and retry['seq'] == sent['seq'], 'idempotent offline send')
    login(b, 'dev-b')
    cursor = 0
    while True:
        page = invoke(b, 'inbox.sync', dict(after=cursor, limit=20))
        match = [x for x in page['items'] if x['seq'] == sent['seq']]
        if match or not page['more']:
            break
        cursor = page['next_after']
    check(len(match) == 1 and match[0]['body'] == msg['body'], 'recipient sync')
    invoke(b, 'inbox.ack', dict(seq=sent['seq']))
    page = invoke(b, 'inbox.sync', dict(after=sent['seq']-1, limit=1))
    check(all(x['seq'] != sent['seq'] for x in page['items']), 'ack removes body from queue')
    cid = uuid.uuid4().hex
    call = invoke(a, 'call.invite', dict(invitation(), call_id=cid))
    check(call['state'] == 'ringing', 'ringing')
    for client, verb, state in ((b, 'accept', 'accepted'), (a, 'end', 'ended')):
        call = invoke(client, 'call.action', dict(call_id=cid, action=verb, version=call['version']))
        check(call['state'] == state, state)


if __name__ == '__main__':
    try:
        main()
    finally:
        for client in (a,b):
            if client.connected:
                client.disconnect()
