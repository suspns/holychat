import json
import os
import secrets
import stat
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
KEYS = ("jwt", "otp", "phone", "index", "limits")


def home():
    return Path(os.getenv("HC_HOME", ROOT / "instance")).resolve()


def init():
    directory = home()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.stat().st_mode & 0o077:
        raise SystemExit("Use a private HC_HOME with chmod 700")
    path = directory / "keys.json"
    if path.exists():
        print("Existing keys preserved")
        return
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump({k: secrets.token_hex(32) for k in KEYS}, stream)
    print("Created private server keys")


def settings():
    directory = home()
    path = directory / "keys.json"
    if not path.is_file():
        raise SystemExit("Run python -m holychat init first")
    if directory.stat().st_mode & 0o077 or stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise SystemExit("Private directory and key file required")
    data = json.loads(path.read_text())
    keys = {k: bytes.fromhex(data[k]) for k in KEYS}
    if len(set(keys.values())) != len(KEYS) or any(len(k) != 32 for k in keys.values()):
        raise ValueError("Invalid keys")
    mode = os.getenv("HC_MODE", "dev")
    if mode not in ("dev", "production"):
        raise ValueError("Unknown HC_MODE")
    dev = mode == "dev"
    url = os.getenv("HC_DATABASE_URL", "sqlite:///" + str(directory / "auth.sqlite"))
    origin = os.getenv("HC_ORIGIN", "http://127.0.0.1:5056")
    parsed = urlsplit(origin)
    redis = os.getenv("HC_REDIS_URL")
    sms = {k: os.getenv("HC_TWILIO_" + k, "") for k in ("SID", "KEY", "SECRET", "FROM")}
    if dev:
        if not url.startswith("sqlite:///") and not (
            url.startswith("postgresql+psycopg://")
            and urlsplit(url).hostname == "127.0.0.1"
        ):
            raise ValueError("Use an isolated development database")
        if origin not in ("http://127.0.0.1:5056", "https://127.0.0.1:5056"):
            raise ValueError("Dev mode is loopback only")
    elif (
        not url.startswith("postgresql+psycopg://")
        or not redis
        or parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or origin != "https://" + parsed.netloc
        or not all(sms.values())
    ):
        raise ValueError(
            "Production requires PostgreSQL, Redis, HTTPS origin and SMS credentials"
        )
    return dict(
        DEV=dev,
        DIRECTORY=directory,
        KEYS=keys,
        DB=url,
        ORIGIN=origin,
        REDIS=redis,
        SMS=sms,
        MAX_CONTENT_LENGTH=8192,
        TRUSTED_HOSTS=[parsed.hostname],
        DAILY_LIMIT=int(os.getenv("HC_DAILY_SMS", "50")),
    )
