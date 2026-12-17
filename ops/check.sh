#!/usr/bin/env bash
# Run from the project root using an active virtual environment.
set -eu
umask 077
unset HC_DATABASE_URL HC_REDIS_URL HC_ORIGIN HC_TURN_SECRET HC_TURN_HOST HC_FCM_PROJECT HC_OPENAI_KEY HC_OPENAI_MODEL
export HC_MODE=dev
HC_HOME=$(mktemp -d)
export HC_HOME
pid=''
finish() {
    if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || true; wait "$pid" || true; fi
    rm -rf -- "$HC_HOME"
}
trap finish EXIT
python - <<'PY'
import socket
with socket.socket() as sock:
    if sock.connect_ex(("127.0.0.1",5056))==0:raise SystemExit("Stop the current test server first.")
PY
python -m holychat init
python -m alembic upgrade head
python -m alembic check
python -m unittest discover
(cd web && npm test && npm run build)
python -m holychat serve > "$HC_HOME/server.log" 2>&1 &
pid=$!
for i in {1..25}; do
    if curl -fs --noproxy '*' http://127.0.0.1:5056/healthz; then break; fi
    sleep 0.4
done
kill -0 "$pid"
python -m tools.demo
python -m tools.chat_demo
python -m tools.load
(cd web && node tests/core.mjs && node tests/ui.mjs)
python - <<'PY'
from holychat.config import home
for f in [home()/'auth.sqlite',home()/'server.log']:
    data=f.read_bytes()
    for sample in (b'private canary 9401',b'secret-note.txt',b'voice bytes',b'Yes, at the library!',b'See you after class?'):
        if sample in data:raise SystemExit('Unexpected cleartext in '+f.name)
print('PASS five canaries absent in SQLite file and server log')
PY
python -m holychat clean
