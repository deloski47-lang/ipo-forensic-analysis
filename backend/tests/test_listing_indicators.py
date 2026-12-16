from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.main import app
from test_acquisition import confirm, create


def test_listing_indicators_preserve_cutoff_and_comparability(local_data_dir):
    with TestClient(app) as client:
        case = create(client)
        confirm(client, case, "Acme")
        stamp = datetime.now(UTC)

        def record(category, value, minutes, publisher="Publisher"):
            evidence = client.post(
                case + "/evidence",
                json={"title": publisher, "evidenceKind": "manual_note"},
            ).json()
            gmp = category == "gmp"
            response = client.post(
                case + "/observations",
                json={
                    "indicatorCode": "GMP-01" if gmp else "DEM-01",
                    "signalCategory": category,
                    "evidenceId": evidence["evidenceId"],
                    "rawValueText": value,
                    "valueNumeric": value,
                    "currency": "INR" if gmp else None,
                    "unit": "INR/share" if gmp else "multiple",
                    "metricDefinition": "Sample",
                    "observedAt": (stamp - timedelta(minutes=minutes)).isoformat(),
                    "definitionMetadata": {
                        "publisher": publisher,
                        "comparisonBasis": "test basis",
                    },
                },
            )
            assert response.is_success, response.text
            key = response.json()["observationId"]
            assert client.post(
                f"{case}/observations/{key}/review", json={"action": "accept"}
            ).is_success

        record("gmp", "-4", 90)
        record("gmp", "0", 60)
        record("subscription_qib", "0", 90)
        record("subscription_qib", "4.5", 60)
        record("gmp", "900", -60)
        indicators = case + "/observations/listing-indicators"
        response = client.get(indicators).json()
        gmp, qib, nii, retail = response["signals"]
        assert gmp["latest"]["value"] == "0"
        assert gmp["trend"]["absoluteChange"] == "4"
        assert qib["trend"]["relativeChangePercent"] is None
        assert response["crossSignals"]["findings"][0]["status"] == "aligned"
        assert response["crossSignals"]["findings"][1]["status"] == "unavailable"
        assert nii["latest"] is None and retail["latest"] is None
        assert response["gmpImpliedPremium"] is None

        record("gmp", "8", 20, publisher="Different source")
        assert client.get(indicators).json()["signals"][0]["trend"] is None
        past = client.get(
            indicators,
            params={"informationCutoffAt": (stamp - timedelta(minutes=10)).isoformat()},
        )
        assert all(s["latest"] is None for s in past.json()["signals"])
