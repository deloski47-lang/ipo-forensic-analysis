from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.api.routes import analysis, cases, evidence, observations, scenarios
from app.main import app


def test_saved_pugh_comparison(local_data_dir, monkeypatch):
    clock = datetime.fromisoformat("2025-11-07T16:20:00+05:30")

    class ReplayClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.astimezone(tz or UTC)

    for route in (cases, evidence, observations, scenarios, analysis):
        monkeypatch.setattr(route, "datetime", ReplayClock)

    with TestClient(app) as client:

        def post(path, data):
            response = client.post("/api/v1" + path, json=data)
            assert response.is_success, response.text
            return response.json()

        def save_run(name, gmp, qib, denominator):
            case = post("/cases", {"enteredName": name})
            path = f"/cases/{case['caseId']}"
            source = post(
                path + "/evidence",
                {
                    "title": "Trial evidence",
                    "sourceUrl": "https://example.org/ipo",
                    "evidenceKind": "web_page",
                },
            )
            eid = source["evidenceId"]
            post(
                path + f"/evidence/{eid}/review",
                {"action": "verify", "rationale": "Test fixture checked"},
            )
            post(
                path + "/identity/confirm",
                {
                    "manualIssue": {
                        "issuerLegalName": name,
                        "displayName": name,
                        "marketSegment": "MAINBOARD",
                        "closeDate": clock.date().isoformat(),
                        "listingDate": (clock.date() + timedelta(days=1)).isoformat(),
                        "priceBandHigh": "100",
                    },
                    "identityEvidenceIds": [eid],
                },
            )
            for category, code, val, unit, metadata in (
                ("gmp", "GMP-01", gmp, "INR/share", {}),
                (
                    "subscription_qib",
                    "DEM-01",
                    qib,
                    "multiple",
                    {
                        "comparisonBasis": "qib offered excluding anchors",
                        "denominatorShares": denominator,
                    },
                ),
            ):
                row = post(
                    path + "/observations",
                    {
                        "signalCategory": category,
                        "indicatorCode": code,
                        "rawValueText": val,
                        "valueNumeric": val,
                        "unit": unit,
                        "currency": "INR" if category == "gmp" else None,
                        "metricDefinition": "Test measurement",
                        "observedAt": (clock - timedelta(minutes=1)).isoformat(),
                        "evidenceId": eid,
                        "definitionMetadata": metadata,
                    },
                )
                post(
                    path + "/observations/" + row["observationId"] + "/review",
                    {"action": "accept"},
                )
            post(
                path + "/scenarios",
                {"label": "Hypothetical", "entryPrice": "100", "exitPrice": "105"},
            )
            run = post(
                path + "/analysis-runs", {"informationCutoffAt": clock.isoformat()}
            )
            return (
                run["analysisRunId"],
                {
                    "evidenceId": eid,
                    "decisionDeadlineAt": (clock + timedelta(minutes=40)).isoformat(),
                },
                path,
            )

        baseline, baseline_stage, _ = save_run("Baseline Ltd", "5", "10", 100)
        clock += timedelta(days=1)
        candidate, stage, path = save_run("Candidate Ltd", "8", "8", 250)
        payload = {
            "candidateRunId": candidate,
            "baselineRunId": baseline,
            "stage": "application",
            "candidateStage": stage,
            "baselineStage": baseline_stage,
            "cohortRationale": "Similar sector and size in fixture.",
        }
        result = post("/pugh-comparisons", payload)
        assert [row["rating"] for row in result["criteria"]] == ["better", "worse"]
        assert (
            result["weightedScore"] == 0
            and result["weightSensitivity"]["stableDirection"] is False
        )
        assert (
            result["criteria"][1]["candidate"]["evidence"][0]["denominatorShares"]
            == 250
        )
        weighted = post(
            "/pugh-comparisons", {**payload, "weights": {"gmp": 3, "qib": 1}}
        )
        assert (
            weighted["weightedScore"] == 2
            and weighted["weightSensitivity"]["stableDirection"] is True
        )
        assert (
            client.get("/api/v1/pugh-comparisons/" + result["comparisonId"]).json()
            == result
        )
        assert (
            len(client.get("/api/v1" + path + "/pugh-comparisons").json()["items"]) == 2
        )
        invalid = client.post(
            "/api/v1/pugh-comparisons", json={**payload, "stage": "listing_morning"}
        )
        assert invalid.status_code == 422
        invalid = client.post(
            "/api/v1/pugh-comparisons", json={**payload, "weights": {"qib": 0}}
        )
        assert invalid.status_code == 422

        clock += timedelta(days=1)
        incomplete, incomplete_stage, _ = save_run("Incomplete Ltd", "12", "30", None)
        partial = post(
            "/pugh-comparisons",
            {
                **payload,
                "candidateRunId": incomplete,
                "candidateStage": incomplete_stage,
            },
        )
        assert partial["criteria"][1]["rating"] == "unavailable"
        assert partial["weightedScore"] is None and partial["weightSensitivity"] is None
        assert partial["coverage"]["comparableCriteria"] == 1

        # Exercise the paired backtest using real API-created analysis/Pugh snapshots
        # and synthetic outcomes. Groww's separate replay uses a real observed outcome.
        samples = []
        for index in range(4):
            clock += timedelta(days=3)
            peer_run, decision, peer_path = save_run(
                f"Backtest Fixture {index} Ltd", "8", "12", 250
            )
            compare = post(
                "/pugh-comparisons",
                {
                    **payload,
                    "candidateRunId": peer_run,
                    "candidateStage": decision,
                },
            )
            assert compare["weightedScore"] == 2
            opening = (clock + timedelta(days=1)).replace(hour=10, minute=0)
            outcome = post(
                peer_path + "/listing-outcomes",
                {
                    "evidenceId": decision["evidenceId"],
                    "exchange": "NSE",
                    "exitReference": "first_5m_vwap",
                    "issuePrice": "100",
                    "exitPrice": "115" if index < 3 else "114",
                    "openingAt": opening.isoformat(),
                    "publishedAt": (opening + timedelta(minutes=6)).isoformat(),
                },
            )
            samples.append(
                {
                    "analysisRunId": peer_run,
                    "decision": decision,
                    "outcomeId": outcome["outcomeId"],
                    "pughComparisonId": compare["comparisonId"],
                }
            )
        study = {
            "label": "Four synthetic IPOs",
            "stage": "application",
            "timelineMode": "archived_replay",
            "exchange": "NSE",
            "exitReference": "first_5m_vwap",
            "samples": samples,
            "cohortDescription": "Synthetic API-contract fixture, same size and sector.",
            "holdoutStartDate": opening.date().isoformat(),
        }
        tested = post("/listing-backtests", study)
        assert tested["status"] == "paired_results"
        assert tested["coverage"]["calibrationByPughDirection"]["1"] == 3
        assert tested["pairedHoldout"]["gmp"]["meanAbsoluteErrorPp"] == "6.0000"
        assert tested["pairedHoldout"]["gmpPlusPugh"]["meanAbsoluteErrorPp"] == "1.0000"
        assert (
            tested["pairedHoldout"]["calibratedGmp"]["meanAbsoluteErrorPp"] == "1.0000"
        )
        assert (
            client.post(
                "/api/v1/listing-backtests",
                json={**study, "pughWeights": {"gmp": 2, "qib": 1}},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/listing-backtests",
                json={**study, "samples": [*samples, samples[-1]]},
            ).status_code
            == 422
        )
