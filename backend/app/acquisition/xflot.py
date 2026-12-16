"""Read-only, opt-in Xflot research preview. Never send a user-supplied URL."""

import json
import os
import re
import time
from datetime import UTC, datetime
from urllib.request import HTTPRedirectHandler, Request, build_opener

from sqlalchemy import text

URL = "https://www.xflot.com/api/public/market/ipos"
CREDIT = "Xflot (https://www.xflot.com)"
LIMIT = 2_000_000


def enabled():
    return os.getenv("IPOFA_XFLOT_PREVIEW", "1") == "1"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def download(url):
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "IPOForensicAnalysis/2.0"})
    with build_opener(NoRedirect).open(request, timeout=8) as response:
        data = response.read(LIMIT + 1)
        if (
            len(data) > LIMIT
            or response.headers.get_content_type() != "application/json"
        ):
            raise ValueError("Unexpected response")
        return data.decode("utf8")


def fetch(db, slug, force, start):
    if slug and not re.fullmatch(r"[a-z0-9-]{1,120}", slug):
        raise ValueError("Invalid directory slug")
    url = URL + ("/" + slug if slug else "?board=MAINBOARD&limit=200")
    now = time.time()
    cache = (
        db.execute(text("SELECT * FROM provider_cache WHERE key=:key"), {"key": url})
        .mappings()
        .first()
    )
    if cache and 0 <= now - cache["stamp"] < (300 if slug else 3600) and not force:
        return json.loads(cache["body"]), url, cache["stamp"], True
    lock = db.execute(
        text("""INSERT INTO provider_cache(key,stamp) VALUES ('cooldown',:now)
        ON CONFLICT(key) DO UPDATE SET stamp=:now WHERE stamp <= :before"""),
        {"now": now, "before": now - 65},
    )
    if not lock.rowcount:
        raise BlockingIOError
    start(url)
    db.commit()
    raw = download(url)
    body = json.loads(raw)
    if (
        not isinstance(body, dict)
        or body.get("ok") is not True
        or not isinstance(body.get("disclaimer"), str)
        or not body["disclaimer"].strip()
    ):
        raise ValueError("Missing provider metadata")
    if not isinstance(body.get("ipo" if slug else "ipos"), dict if slug else list):
        raise TypeError("Invalid payload")
    stamp = time.time()
    db.execute(
        text(
            "INSERT OR REPLACE INTO provider_cache(key,stamp,body) VALUES (:key,:stamp,:body)"
        ),
        {"key": url, "stamp": stamp, "body": raw},
    )
    db.commit()
    return body, url, stamp, False


def normalized(name):
    name = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    return re.sub(r"(?: (?:ipo|limited|ltd))+$", "", name)


def match(rows, name):
    hits = [
        r
        for r in rows
        if isinstance(r, dict)
        and r.get("board") == "MAINBOARD"
        and isinstance(r.get("name"), str)
        and normalized(r["name"]) == normalized(name)
    ]
    return hits[0] if len(hits) == 1 else None


def timestamp(stamp):
    return datetime.fromtimestamp(stamp, UTC).isoformat().replace("+00:00", "Z")
