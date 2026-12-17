"""One gevent worker, behind loopback TLS only. Do not preload."""

import os
from holychat import create_app

if (
    os.getenv("HC_MODE", "dev") != "dev"
    or os.getenv("HC_ORIGIN") != "https://127.0.0.1:5056"
):
    raise RuntimeError("Private rehearsal settings required")
app = create_app()
app.extensions["socketio"].start_background_task(app.extensions["hub"].run)
