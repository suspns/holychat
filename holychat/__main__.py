import logging
import os
import re
import sys
import time

from werkzeug.serving import WSGIRequestHandler

from . import create_app
from .config import init
from .store import clean


class LocalHandler(WSGIRequestHandler):
    """A completed WebSocket upgrade must never be reused for another HTTP request."""

    def run_wsgi(self):
        try:
            super().run_wsgi()
        finally:
            if self.headers.get("Upgrade", "").lower() == "websocket":
                self.close_connection = True


def main():
    os.umask(0o077)
    command = sys.argv[1:]
    if command == ["init"]:
        return init()
    app = create_app()
    if command == ["wake"]:
        from .push import run

        with app.app_context():
            run()
        return
    if command == ["codes"] and app.config["DEV"]:
        from .models import Challenge
        from .store import now, tx

        with app.app_context(), tx() as db:
            for p in (app.config["DIRECTORY"] / "outbox").glob("*"):
                c = db.get(Challenge, p.name)
                if c and c.expires_at > now() and c.consumed_at is None:
                    print(p.name[:6], p.read_text())
        return
    if command == ["clean"]:
        with app.app_context():
            clean()
        folder = app.config["DIRECTORY"] / "outbox"
        if app.config["DEV"] and folder.exists():
            for p in folder.iterdir():
                if (
                    re.fullmatch("[0-9a-f]{32}", p.name)
                    and p.stat().st_mtime < time.time() - 180
                ):
                    p.unlink(missing_ok=True)
        print("Expired state and queued account deletions processed")
        return
    if (
        command == ["serve"]
        and app.config["DEV"]
        and app.config["ORIGIN"].startswith("http://")
    ):
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        print("Development API on http://127.0.0.1:5056", flush=True)
        app.extensions["socketio"].start_background_task(app.extensions["hub"].run)
        return app.extensions["socketio"].run(
            app,
            host="127.0.0.1",
            request_handler=LocalHandler,
            port=5056,
            debug=False,
            use_reloader=False,
            allow_unsafe_werkzeug=True,
        )
    raise SystemExit(
        "Usage: python -m holychat init | serve (dev only) | codes | clean | wake"
    )


if __name__ == "__main__":
    main()
