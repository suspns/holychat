"""Fixed local protocol samples. These bytes are public test data, never encryption."""
from base64 import b64encode

DEVICES = ('dev-a', 'dev-b', 'dev-c')
SAMPLES = tuple(b64encode(bytes([n]) * 32).decode() for n in (1, 2))


def packet():
    return dict(client_id='sample-1', target_device='dev-b', roster_version=1,
                ttl_s=3600, body=SAMPLES[0])


def invitation():
    return dict(call_id='demo-call', target_device='dev-b', box=SAMPLES[0])
