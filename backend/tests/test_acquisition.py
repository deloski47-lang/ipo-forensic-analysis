import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.acquisition import xflot
from app.db import get_session_factory
from app.main import app


def unlock():
    with get_session_factory()() as db:
        db.execute(text("DELETE FROM provider_cache WHERE key='cooldown'"))
        db.commit()


def confirm(client, path, name):
    evidence = client.post(
        path + "/evidence",
        json={"title": "Offer document", "evidenceKind": "manual_note"},
    ).json()
    eid = evidence["evidenceId"]
    client.post(
        path + "/evidence/" + eid + "/review",
        json={"action": "verify", "rationale": "Compared with offer document."},
    )
    response = client.post(
        path + "/identity/confirm",
        json={
            "manualIssue": {
                "issuerLegalName": name + " Limited",
                "displayName": name + " IPO",
                "marketSegment": "MAINBOARD",
            },
            "identityEvidenceIds": [eid],
        },
    )
    assert response.status_code == 200, response.text


def create(client, name="Acme"):
    return (
        "/api/v1/cases/"
        + client.post("/api/v1/cases", json={"enteredName": name + " IPO"}).json()[
            "caseId"
        ]
    )


def test_offline(local_data_dir, monkeypatch):
    monkeypatch.setenv("IPOFA_XFLOT_PREVIEW", "0")
    with TestClient(app) as client:
        path = create(client) + "/acquisition"
        response = client.post(path + "/run", json={}).json()
        assert response["overallStatus"] == "not_enabled" and not response["attempts"]
        assert client.get(path + "/latest").json() == response
        assert (
            client.post(path + "/run", json={"url": "https://example.org"}).status_code
            == 422
        )


def test_directory_and_detail(local_data_dir, monkeypatch):
    row = {
        "name": "Acme Limited",
        "slug": "acme-ipo",
        "board": "MAINBOARD",
        "lotSize": 12,
    }
    detail = dict(
        row,
        gmp=[{"gmp": -3, "observedAt": "2026-01-01"}],
        subs=[
            {"category": "QIB", "timesSub": 0},
            {"category": "TOTAL", "timesSub": 40},
        ],
    )
    calls = []

    def fetch(url):
        calls.append(url)
        data = {"ipos": [row]} if "?" in url else {"ipo": detail}
        return json.dumps(dict(data, ok=True, disclaimer="unofficial example"))

    monkeypatch.setattr(xflot, "download", fetch)
    monkeypatch.setenv("IPOFA_XFLOT_PREVIEW", "1")
    with TestClient(app) as client:
        path = create(client)
        assert len(calls) == 1
        assert not client.get(path + "/observations").json()["items"]
        confirm(client, path, "Acme")
        assert len(calls) == 1
        assert (
            "65 seconds" in client.get(path + "/acquisition/latest").json()["message"]
        )
        unlock()
        response = client.post(path + "/acquisition/run", json={}).json()
        assert len(calls) == 2 and calls[-1].endswith("/acme-ipo")
        assert response["overallStatus"] == "partial"
        items = client.get(path + "/observations").json()["items"]
        assert {i["valueNumeric"] for i in items} == {"0", "-3"}
        assert all(
            i["reviewStatus"] == "candidate" and not i["observedAt"] for i in items
        )
        assert client.get(path + "/analysis/readiness").json()["sourceCoverage"]
        assert (
            client.get(path + "/acquisition/attempts?signalCategory=gmp").json()[
                "total"
            ]
            == 2
        )
        assert not client.post(path + "/acquisition/run", json={}).json()["attempts"]
        assert client.get(path + "/observations").json()["total"] == 2
        assert (
            client.post(
                path + "/acquisition/run",
                json={"forceRefresh": True, "signalCategories": ["gmp"]},
            ).json()["categories"][0]["status"]
            == "blocked"
        )


@pytest.mark.parametrize(
    "mode", ["timeout", "malformed", "sme", "ambiguous", "conflict"]
)
def test_sources(local_data_dir, monkeypatch, mode):
    row = {"board": "MAINBOARD", "name": "Acme", "slug": "acme", "lastGmp": 1}

    def fetch(url):
        if mode == "timeout":
            raise TimeoutError
        if mode == "malformed":
            return "{}"
        if mode == "sme":
            row["board"] = "SME"
        if mode == "conflict":
            row["gmpDisputed"] = True
        return json.dumps(
            {
                "ok": True,
                "disclaimer": "Example",
                "ipos": [row] * (2 if mode == "ambiguous" else 1),
            }
        )

    monkeypatch.setattr(xflot, "download", fetch)
    monkeypatch.setenv("IPOFA_XFLOT_PREVIEW", "1")
    with TestClient(app) as client:
        path = create(client)
        response = client.get(path + "/acquisition/latest").json()
        assert response["overallStatus"] == {
            "timeout": "failed",
            "malformed": "failed",
            "conflict": "partial",
        }.get(mode, "unavailable")
        assert not client.get(path + "/observations").json()["items"]
        assert client.get(path + "/evidence").json()["total"] == int(mode == "conflict")


def test_enabled_additional_feeds_keep_provenance_and_reject_partial_book(
    local_data_dir, monkeypatch
):
    from app.acquisition import additional

    monkeypatch.setenv("IPOFA_ADDITIONAL_SOURCES", "1")
    manifest = {
        "name": "Acme Limited",
        "board": "mainboard",
        "slug": "acme",
        "symbol": "ACME",
    }
    detail = dict(
        manifest,
        basis="lower_bound",
        lower_bound_times=97,
        categories={
            "QIB": {"times": 2.5, "bid": 25, "offered": 10},
            "NII": {"times": 3, "bid": 30, "offered": 10},
            "RII": {"times": 0, "bid": 0, "offered": 10},
            "EMP": {"times": 20, "bid": 200, "offered": 10},
        },
    )
    gmp = {
        "attribution": "Example publisher",
        "license": "CC-BY-4.0",
        "sample": True,
        "ipos": [{"name": "Acme Limited", "type": "Mainboard", "gmp_median": -5}],
    }

    def download(url):
        return json.dumps(
            {
                additional.SUBSCRIPTION: {"issues": [manifest]},
                additional.SUBSCRIPTION + "?symbol=ACME": detail,
                additional.GMP: gmp,
            }[url]
        )

    monkeypatch.setattr(xflot, "download", download)
    with TestClient(app) as client:
        path = create(client)
        confirm(client, path, "Acme")
        rows = client.get(path + "/observations").json()["items"]
        assert {row["indicatorCode"]: row["valueNumeric"] for row in rows} == {
            "DEM-01": "2.5",
            "DEM-02": "3",
            "DEM-03": "0",
            "GMP-01": "-5",
        }
        assert all(row["reviewStatus"] == "candidate" for row in rows)
        assert len({row["evidenceId"] for row in rows}) == 2
        assert (
            client.get(path + "/acquisition/latest").json()["overallStatus"]
            == "partial"
        )
        pending = client.get(path + "/analysis/readiness").json()["sourceCoverage"]
        assert len([s for s in pending if s["signalCategory"] == "gmp"]) == 2
        assert not client.post(path + "/acquisition/run", json={}).json()["attempts"]
        assert client.get(path + "/observations").json()["total"] == 4

    detail["subscription_pending"] = True
    monkeypatch.setattr(
        additional,
        "fetch",
        lambda db, url, force, start: (
            {"issues": [manifest]} if url == additional.SUBSCRIPTION else detail,
            0,
        ),
    )
    result = additional.lookup(
        None, additional.SUBSCRIPTION, ["Acme"], False, lambda _: None
    )
    assert result[0]["subs"] == []
