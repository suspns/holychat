"""Small fixed local smoke test using only the synthetic OTP mailbox."""

import os
import time
from concurrent.futures import ThreadPoolExecutor
from statistics import mean
import requests
from .client import DeviceClient, ORIGIN, mailbox


def main():
    if os.getenv("HC_MODE", "dev") != "dev":
        raise SystemExit("Use a disposable dev instance only")
    phone = "+12025550138"
    c = DeviceClient()

    def call(path, data=None, access=None):
        method = "GET" if data is None else "POST"
        with requests.Session() as s:
            s.trust_env = False
            r = s.request(
                method,
                ORIGIN + path,
                json=data,
                headers=c.headers(method, path, access),
                allow_redirects=False,
                timeout=8,
            )
            if not r.ok:
                raise SystemExit("Unexpected HTTP " + str(r.status_code))
            return r.json() if r.content else {}

    request = call("/v1/auth/otp", c.start(phone=phone))
    token = call("/v1/auth/verify", mailbox(request["challenge_id"], phone))[
        "access_token"
    ]

    def read(_):
        t = time.perf_counter()
        if call("/v1/sealed", access=token) != {"items": []}:
            raise SystemExit("Expected an isolated empty inbox.")
        return (time.perf_counter() - t) * 1000

    with ThreadPoolExecutor(4) as pool:
        times = sorted(pool.map(read, range(40)))
    call("/v1/auth/logout", {}, token)
    print(
        f"PASS 40 signed empty inbox reads / 4 threads. Mean {mean(times):.1f} ms, p95 {times[37]:.1f} ms"
    )


if __name__ == "__main__":
    main()
