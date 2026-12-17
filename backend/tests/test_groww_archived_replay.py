"""Replay documented Groww IPO snapshots through the production HTTP endpoints.

Only the capture clock is simulated. No application database or production timestamps
are changed. Archived live-blog timestamps are used as publication/effective times
when the underlying exchange tick time is unspecified.
"""

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.api.routes import cases, evidence, observations, scenarios, signal_import
from app.main import app

OFFER = "https://indiaipo.jpmorgan.com/content/dam/jpmorgan/documents/india-private-limited/billionbrains-garage-groww-opens-today-ad.pdf"
TERMS = "https://www.nseindia.in/market-data/issue-information?series=EQ&symbol=GROWW&type=Past"
BIDDING = "https://m.economictimes.com/markets/stocks/live-blog/groww-ipo-gmp-billionbrains-garage-ventures-subscription-status-price-band-share-price-listing-date-expert-review/amp_liveblog/125122024.cms"
LISTING = "https://economictimes.indiatimes.com/markets/stocks/live-blog/groww-share-price-live-updates-groww-ipo-listing-price-gmp-date-and-time-latest-market-news-24-oct-2025/liveblog/125263293.cms"
APPLICATION_VIEW = "2025-11-07T16:35:00+05:30"
LISTING_VIEW = "2025-11-12T09:00:00+05:30"
HEADER = "signal,value,observed_at,published_at,retrieved_at,publisher"


def test_groww_archived_replay(local_data_dir, monkeypatch):
    current = datetime.fromisoformat("2025-11-04T12:00:00+05:30")

    class ReplayClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return current.astimezone(tz or UTC)

    for route in (cases, evidence, observations, scenarios):
        monkeypatch.setattr(route, "datetime", ReplayClock)
    monkeypatch.setattr(
        signal_import, "now_iso", lambda: current.astimezone(UTC).isoformat()
    )

    with TestClient(app) as client:

        def post(path, payload):
            response = client.post(path, json=payload)
            assert response.is_success, response.text
            return response.json()

        case = post("/api/v1/cases", {"enteredName": "Groww IPO archived replay"})
        path = "/api/v1/cases/" + case["caseId"]

        def cite(title, url, note):
            item = post(
                path + "/evidence",
                {
                    "title": title,
                    "sourceUrl": url,
                    "evidenceKind": "web_page",
                    "notes": note,
                },
            )
            post(
                path + f"/evidence/{item['evidenceId']}/review",
                {
                    "action": "verify",
                    "rationale": "Checked the cited archive for this replay.",
                },
            )
            return item["evidenceId"]

        offer = cite(
            "Groww offer opening advertisement",
            OFFER,
            "Price band and offer timetable.",
        )
        terms = cite(
            "NSE Groww issue information",
            TERMS,
            "7 November 17:00 IST UPI mandate cutoff.",
        )
        post(
            path + "/identity/confirm",
            {
                "manualIssue": {
                    "issuerLegalName": "Billionbrains Garage Ventures Limited",
                    "displayName": "Groww IPO",
                    "marketSegment": "MAINBOARD",
                    "openDate": "2025-11-04",
                    "closeDate": "2025-11-07",
                    "listingDate": "2025-11-12",
                    "priceBandLow": "95",
                    "priceBandHigh": "100",
                },
                "identityEvidenceIds": [offer, terms],
            },
        )

        def import_rows(eid, rows):
            csv = "\n".join(
                [
                    HEADER,
                    *[
                        f"{signal},{value},{observed},{published},{current.isoformat()},The Economic Times"
                        for signal, value, observed, published in rows
                    ],
                ]
            )
            response = client.post(
                path + "/observations/import",
                params={"evidence_id": eid},
                files={"file": ("archive.csv", csv, "text/csv")},
            )
            assert response.status_code == 201, response.text
            for row in response.json()["items"]:
                post(
                    path + f"/observations/{row['observationId']}/review",
                    {"action": "accept"},
                )

        current = datetime.fromisoformat("2025-11-07T16:31:00+05:30")
        bidding = cite(
            "ET Groww day-three live snapshots",
            BIDDING,
            "Reported quotes and category multiples. Live-blog post times proxy for underlying observation times. "
            "The intraday category denominators were not supplied with these posts.",
        )
        day = "2025-11-07T"
        pairs = [
            ("GMP", "5.50", "14:37:22"),
            ("GMP", "5.00", "16:30:00"),
            ("QIB", "16.32", "15:00:29"),
            ("QIB", "22.02", "15:58:07"),
            ("NII", "12.00", "15:00:29"),
            ("NII", "14.15", "15:58:07"),
            ("RETAIL", "8.55", "15:00:29"),
            ("RETAIL", "9.19", "15:58:07"),
        ]
        import_rows(
            bidding,
            [
                (signal, value, day + time + "+05:30", day + time + "+05:30")
                for signal, value, time in pairs
            ],
        )
        post(
            path + "/scenarios",
            {
                "label": "Illustrative GMP-implied gross scenario",
                "entryPrice": "100",
                "exitPrice": "105",
            },
        )

        current = datetime.fromisoformat("2025-11-12T08:05:00+05:30")
        listing = cite(
            "ET Groww listing-morning quote",
            LISTING,
            "₹5 quote at 07:02 IST, published in the 08:04:07 IST live-blog entry.",
        )
        import_rows(
            listing,
            [("GMP", "5", "2025-11-12T07:02:00+05:30", "2025-11-12T08:04:07+05:30")],
        )

        def replay(cutoff):
            check = client.get(
                path + "/observations/listing-indicators",
                params={"informationCutoffAt": cutoff},
            )
            assert check.is_success, check.text
            run = post(path + "/analysis-runs", {"informationCutoffAt": cutoff})
            report = post(path + "/reports", {"analysisRunId": run["analysisRunId"]})
            sections = {
                section["sectionCode"]: section for section in report["sections"]
            }
            return check.json(), sections, run["analysisRunId"]

        apply, apply_sections, apply_id = replay(APPLICATION_VIEW)
        current = datetime.fromisoformat(LISTING_VIEW)
        morning, morning_sections, morning_id = replay(LISTING_VIEW)
        assert [signal["latest"]["value"] for signal in apply["signals"]] == [
            "5",
            "22.02",
            "14.15",
            "9.19",
        ]
        assert [finding["status"] for finding in apply["crossSignals"]["findings"]] == [
            "divergent",
            "divergent",
            "divergent",
            "aligned",
            "aligned",
        ]
        assert (
            "GMP falling and QIB rising"
            in apply_sections["cross_signals"]["bodyMarkdown"]
        )
        assert bidding in apply_sections["cross_signals"]["relatedEvidenceIds"]
        assert listing not in apply_sections["listing_indicators"]["relatedEvidenceIds"]
        assert (
            apply["gmpImpliedPremium"]["percent"]
            == morning["gmpImpliedPremium"]["percent"]
            == "5"
        )
        assert (
            morning["signals"][0]["latest"]["observedAt"] == "2025-11-12T01:32:00+00:00"
        )
        assert all(signal["latest"] is None for signal in morning["signals"][1:])
        assert all(
            finding["status"] == "unavailable"
            for finding in morning["crossSignals"]["findings"]
        )
        assert listing in morning_sections["listing_indicators"]["relatedEvidenceIds"]
        assert (
            "no eligible observation"
            in morning_sections["listing_indicators"]["bodyMarkdown"]
        )

        current = datetime.fromisoformat("2025-11-12T12:01:00+05:30")
        outcome_evidence = cite(
            "Reuters NSE opening and IPO issue price",
            "https://www.reuters.com/world/india/growws-parent-lists-12-premium-after-754-million-india-ipo-2025-11-12/",
            "NSE opening ₹112 and issue price ₹100. Listing at 10:00 IST is also reported in the ET listing live blog.",
        )
        outcome = post(
            path + "/listing-outcomes",
            {
                "evidenceId": outcome_evidence,
                "exchange": "NSE",
                "exitReference": "opening",
                "issuePrice": "100",
                "exitPrice": "112",
                "openingAt": "2025-11-12T10:00:00+05:30",
                "publishedAt": "2025-11-12T12:00:28+05:30",
            },
        )
        assert client.get(path + "/listing-outcomes").json()["items"] == [outcome]
        for stage, run_id, deadline, deadline_source in (
            ("application", apply_id, "2025-11-07T17:00:00+05:30", terms),
            ("listing_morning", morning_id, "2025-11-12T10:00:00+05:30", listing),
        ):
            request = {
                "label": f"Groww archived NSE opening: {stage}",
                "stage": stage,
                "timelineMode": "archived_replay",
                "exchange": "NSE",
                "exitReference": "opening",
                "holdoutStartDate": "2025-11-12",
                "cohortDescription": "One archived workflow check; no fitted Pugh calibration.",
                "samples": [
                    {
                        "analysisRunId": run_id,
                        "outcomeId": outcome["outcomeId"],
                        "decision": {
                            "decisionDeadlineAt": deadline,
                            "evidenceId": deadline_source,
                        },
                    }
                ],
            }
            report = post("/api/v1/listing-backtests", request)
            assert report["status"] == "gmp_only"
            assert report["coverage"]["holdoutWithBothForecasts"] == 0
            assert report["gmpAllEligibleHoldout"]["meanAbsoluteErrorPp"] == "7.0000"
            assert report["cases"][0]["actualNetPercent"] == "12.0000"
            assert report["cases"][0]["forecastNetPercent"] == {"gmp": "5.0000"}
            saved = client.get("/api/v1/listing-backtests/" + report["backtestId"])
            assert saved.json() == report
            mismatch = client.post(
                "/api/v1/listing-backtests", json={**request, "exchange": "BSE"}
            )
            assert mismatch.status_code == 422
        assert len(client.get("/api/v1/listing-backtests").json()["items"]) == 2
