"""Documented, keyless IPOS Markets subscription and GMP Today sample feeds."""

import json
import os
import re
import time
from urllib.parse import urlencode

from sqlalchemy import text

from app.acquisition import xflot

SUBSCRIPTION = "https://ipos.markets/api/v1/subscription"
GMP = "https://gmptoday.in/api/gmp.json"
SUB_CATS = ("subscription_qib", "subscription_nii", "subscription_retail")
SOURCES = (
    ("IPOS Markets (https://ipos.markets)", SUB_CATS, SUBSCRIPTION),
    ("GMP Today (https://gmptoday.in)", ("gmp",), GMP),
)


def enabled():
    return os.getenv("IPOFA_ADDITIONAL_SOURCES", "1") == "1"


def fetch(db, url, force, start):
    cached = db.execute(
        text("SELECT body,stamp FROM provider_cache WHERE key=:url"), {"url": url}
    ).first()
    now = time.time()
    if (
        cached
        and now - cached.stamp < (3600 if url == SUBSCRIPTION else 300)
        and not force
    ):
        return json.loads(cached.body), cached.stamp
    lock = "cooldown:" + url
    updated = db.execute(
        text("""INSERT INTO provider_cache(key,stamp) VALUES (:lock,:now)
        ON CONFLICT(key) DO UPDATE SET stamp=:now WHERE stamp<=:before"""),
        {"lock": lock, "now": now, "before": now - 65},
    )
    if not updated.rowcount:
        raise BlockingIOError
    start(url)
    db.commit()
    raw = xflot.download(url)
    body = json.loads(raw)
    if not isinstance(body, dict):
        raise TypeError("Expected a JSON object")
    if url == GMP and (
        body.get("license") != "CC-BY-4.0" or not body.get("attribution")
    ):
        raise ValueError("Missing expected source licence or attribution")
    if url in (GMP, SUBSCRIPTION) and not isinstance(
        body.get("ipos" if url == GMP else "issues"), list
    ):
        raise ValueError("Missing IPO directory")
    stamp = time.time()
    db.execute(
        text(
            "INSERT OR REPLACE INTO provider_cache(key,stamp,body) VALUES (:url,:stamp,:body)"
        ),
        {"url": url, "stamp": stamp, "body": raw},
    )
    db.commit()
    return body, stamp


def select(rows, board_key, name):
    names = {xflot.normalized(value) for value in name if value}
    hits = [
        row
        for row in rows
        if isinstance(row, dict)
        and str(row.get(board_key)).lower() == "mainboard"
        and isinstance(row.get("name"), str)
        and xflot.normalized(row["name"]) in names
    ]
    return hits[0] if len(hits) == 1 else None


def lookup(db, endpoint, names, force, start):
    body, stamp = fetch(db, endpoint, force, start)
    row = select(
        body["ipos" if endpoint == GMP else "issues"],
        "type" if endpoint == GMP else "board",
        names,
    )
    if row is None:
        return None
    if endpoint == GMP:
        record = {
            "name": row["name"],
            "gmp": [
                {
                    "gmp": row.get("gmp_median"),
                    "source": "gmptoday.in aggregated median",
                    "confidence": row.get("confidence"),
                    "range": [row.get("gmp_min"), row.get("gmp_max")],
                    "reportedFeedUpdate": body.get("updated_at"),
                    "sample": body.get("sample"),
                }
            ],
            "openDate": row.get("open_date"),
            "closeDate": row.get("close_date"),
            "listingDate": row.get("listing_date"),
            "priceMax": row.get("price_band"),
        }
        return (
            record,
            endpoint,
            stamp,
            "CC BY 4.0 · "
            + str(body["attribution"])
            + " · Unofficial sample. Normalized to INR/share; feed time is not quote time.",
        )

    slug = row.get("slug")
    key = row.get("symbol") or row.get("bse") or slug
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9-]{1,120}", key):
        raise ValueError("Invalid subscription lookup key")
    url = endpoint + "?" + urlencode({"symbol": key})
    detail, stamp = fetch(db, url, force, start)
    if not select([detail], "board", names) or detail.get("slug") != slug:
        return None
    categories = detail.get("categories")
    if not isinstance(categories, dict):
        raise TypeError("Missing category book")
    rows = []
    if not detail.get("subscription_pending") and not detail.get("bse_exchange_only"):
        for code, segment in (("QIB", "QIB"), ("NII", "NII"), ("RII", "RETAIL")):
            quote = categories.get(code) or {}
            offered, bid, times = (quote.get(k) for k in ("offered", "bid", "times"))
            if type(times) not in (int, float) or not 0 <= times < 1e12:
                continue
            if offered is not None and (type(offered) is not int or offered <= 0):
                continue
            if type(bid) is not int or bid < 0:
                continue
            if offered is not None and abs(bid / offered - times) > 0.011:
                continue
            rows.append(
                {
                    "category": segment,
                    "timesSub": times,
                    "offered": offered,
                    "denominatorChecked": offered is not None,
                    "bid": bid,
                    "observedAt": detail.get("as_of"),
                    "source": detail.get("source"),
                    "venue": detail.get("venue"),
                    "basis": detail.get("basis"),
                    "final": detail.get("final"),
                }
            )
    return (
        {
            "name": detail["name"],
            "subs": rows,
            "subscriptionBook": {
                k: detail.get(k)
                for k in (
                    "categories",
                    "basis",
                    "as_of",
                    "status",
                    "source",
                    "subscription_pending",
                    "bse_exchange_only",
                )
            },
        },
        url,
        stamp,
        "MIT-licensed curation by ipos.markets. Upstream data © NSE/BSE/SEBI/registrars.",
    )
