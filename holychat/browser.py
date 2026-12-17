from flask import Blueprint, abort, send_from_directory
from flask import current_app as app

from .config import ROOT

ui = Blueprint("ui", __name__)


@ui.get("/")
@ui.get("/<path:path>")
def index(path="index.html"):
    if not app.config["DEV"] or path.startswith("v1/"):
        abort(404)
    return send_from_directory(ROOT / "web" / "dist", path)


@ui.after_request
def headers(response):
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self' ws://127.0.0.1:5056 wss://127.0.0.1:5056; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    return response
