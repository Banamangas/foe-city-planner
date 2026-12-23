"""Authenticated reads for the publisher. Report only public quota counts in CI."""
import json
import math
import os
from pathlib import Path
import shutil
import sys
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class QuotaError(RuntimeError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    # Do not forward the private key to a redirected host.
    def redirect_request(self, *args):
        return None


urlopen = build_opener(_NoRedirect).open
BASE = "https://foe-buildings.duckdns.org"


def report(message):
    print(message, file=sys.stderr)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf-8") as summary:
            print(message, file=summary)


def retry_seconds(value):
    if not value:
        return None
    try:
        if value.isascii() and value.isdigit():
            return int(value)
        target = parsedate_to_datetime(value)
        return max(0, math.ceil((target - datetime.now(timezone.utc)).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        return None


class Client:
    def __init__(self):
        self.remaining = None
        self.warned = False

    def require(self, needed):
        if self.remaining is not None and needed > self.remaining:
            msg = (f"Refresh needs {needed} more requests, only {self.remaining} remain. "
                   "Publication stopped. Check auth.py stats --id ID --need 38 before retrying.")
            report(msg)
            raise QuotaError(msg)

    def get(self, path, output=None):
        req = Request(BASE + path, headers={"X-API-Key": os.environ["FOE_API_KEY"]})
        for attempt in range(2):
            try:
                response = urlopen(req, timeout=90)
            except HTTPError as exc:
                if exc.code != 429:
                    raise
                delay = retry_seconds(exc.headers.get("Retry-After"))
                exc.close()
                if not attempt and delay is not None and delay <= 60:
                    delay = max(1, delay)
                    report(f"HTTP 429. Retrying once in {delay} seconds.")
                    time.sleep(delay)
                    continue
                wait = (f"Retry-After is {delay} seconds for the next slot."
                        if delay is not None else "No usable Retry-After header.")
                msg = f"HTTP 429. {wait} Check quota for a full run before retrying."
                report(msg)
                raise QuotaError(msg) from None
            with response:
                remaining = response.headers.get("X-RateLimit-Remaining")
                if remaining is not None:
                    if not remaining.isascii() or not remaining.isdigit():
                        raise QuotaError("Invalid remaining quota header")
                    self.remaining = int(remaining)
                elif response.headers.get("X-RateLimit-Limit") == "0":
                    self.remaining = None
                elif self.remaining is not None:
                    self.remaining = max(0, self.remaining - 1)
                elif not self.warned:
                    report("Quota headers unavailable. Using HTTP 429 handling only.")
                    self.warned = True
                if output is None:
                    return json.load(response)
                with output.open("wb") as stream:
                    shutil.copyfileobj(response, stream)
                return None

    def catalogue(self, path):
        return self.get("/api/v1/catalogue/" + path)


if __name__ == "__main__":
    try:
        print(json.dumps(Client().get("/status")))
    except QuotaError as exc:
        sys.exit(str(exc))
