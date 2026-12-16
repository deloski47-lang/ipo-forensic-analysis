from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.main import app


def test_cutoff_and_signal_quality(local_data_dir):
    with TestClient(app) as client:
        case = client.post("/api/v1/cases", json={"enteredName": "Example IPO"}).json()
        path = f"/api/v1/cases/{case['caseId']}/observations"
        evidence = client.post(
            f"/api/v1/cases/{case['caseId']}/evidence",
            json={"title": "Snapshots", "evidenceKind": "manual_note"},
        ).json()
        observed = datetime.now(UTC) - timedelta(hours=1)

        def add(value, time):
            response = client.post(
                path,
                json={
                    "indicatorCode": "GMP-01",
                    "signalCategory": "gmp",
                    "valueNumeric": value,
                    "rawValueText": value,
                    "unit": "INR/share",
                    "currency": "INR",
                    "metricDefinition": "Unofficial premium per share",
                    "observedAt": time.isoformat() if time else None,
                    "evidenceId": evidence["evidenceId"],
                },
            )
            assert response.status_code == 201, response.text
            key = response.json()["observationId"]
            assert client.post(
                f"{path}/{key}/review", json={"action": "accept"}
            ).is_success
            return key

        zero = add("0", observed)
        stale = add("8", observed - timedelta(days=2))
        untimed = add("4", None)
        future = add("12", observed + timedelta(days=1))
        quality = client.get(path + "/quality").json()
        assert quality["signals"][0]["eligibleCount"] == 1
        assert quality["signals"][1]["status"] == "missing"
        indexed = {item["observationId"]: item for item in quality["observations"]}
        assert indexed[zero]["eligible"]
        assert "stale" in indexed[stale]["reasons"]
        assert "timestamp_unknown" in indexed[untimed]["reasons"]
        assert "after_cutoff" in indexed[future]["reasons"]

        add("1", observed)
        quality = client.get(path + "/quality").json()
        assert quality["signals"][0]["eligibleCount"] == 0
        assert "same_time_disagreement" in next(
            row["reasons"]
            for row in quality["observations"]
            if row["observationId"] == zero
        )

        earlier = client.get(
            path + "/quality", params={"informationCutoffAt": observed.isoformat()}
        )
        assert earlier.json()["observations"] == []
        assert (
            client.get(
                path + "/quality", params={"informationCutoffAt": "2025-01-01T10:00:00"}
            ).status_code
            == 422
        )
