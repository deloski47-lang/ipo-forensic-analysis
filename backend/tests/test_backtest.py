from datetime import UTC, date, datetime
from decimal import Decimal

from app.evaluation.backtest import evaluate, exit_return


def test_chronological_paired_comparison_and_publication_embargo():
    def record(name, listing, cutoff, published, gmp, actual, score):
        day = datetime.fromisoformat(cutoff + "T09:00:00+00:00")
        return {
            "run_id": name,
            "case_id": name,
            "issuer": name,
            "listing_date": date.fromisoformat(listing),
            "cutoff": day,
            "deadline": day,
            "deadline_evidence_id": name,
            "input_hash": name,
            "gmp_evidence": [],
            "outcome": {"publishedAt": published, "recordedAt": published},
            "pugh_id": name if score is not None else None,
            "pugh_score": score,
            "gmp_percent": Decimal(gmp),
            "gmp_forecast": Decimal(gmp),
            "actual": Decimal(actual),
            "predictions": {},
            "exclusion": None,
            "pugh_gap": None,
        }

    earlier = "2025-01-15T10:00:00+00:00"
    records = [
        record(f"up{i}", "2025-01-15", "2025-01-14", earlier, 5, 12, 1)
        for i in range(3)
    ] + [
        record(f"down{i}", "2025-01-15", "2025-01-14", earlier, 15, 7, -1)
        for i in range(3)
    ]
    records += [
        record(
            "late", "2025-01-24", "2025-01-23", "2025-01-24T10:00:00+00:00", 5, 100, 1
        ),
        record(
            "test-up", "2025-01-25", "2025-01-24", "2025-01-25T10:00:00+00:00", 5, 12, 1
        ),
        record(
            "test-down",
            "2025-01-26",
            "2025-01-25",
            "2025-01-26T10:00:00+00:00",
            15,
            7,
            -1,
        ),
        record(
            "test-missing",
            "2025-01-27",
            "2025-01-25",
            "2025-01-27T10:00:00+00:00",
            10,
            -3,
            None,
        ),
        record(
            "test-no-calibration",
            "2025-01-28",
            "2025-01-27",
            "2025-01-28T10:00:00+00:00",
            5,
            6,
            0,
        ),
    ]
    result = evaluate(records, date(2025, 1, 25), 3)
    assert result["coverage"]["calibrationByPughDirection"] == {"-1": 3, "0": 0, "1": 3}
    assert result["gmpAllEligibleHoldout"]["count"] == 4
    assert result["gmpAllEligibleHoldout"]["lossesMissed"] == 1
    assert result["pairedHoldout"]["gmp"]["meanAbsoluteErrorPp"] == "7.5000"
    assert result["pairedHoldout"]["calibratedGmp"]["count"] == 2
    assert result["pairedHoldout"]["gmpPlusPugh"]["meanAbsoluteErrorPp"] == "0.0000"
    assert result["pairedSurprises"]["lowGmpUpside"]["gmpPlusPugh"]["hits"] == 1
    assert (
        result["pairedSurprises"]["highGmpDisappointment"]["gmpPlusPugh"]["hits"] == 1
    )
    assert "not available" in result["cases"][6]["excludedReason"]
    assert "Too few" in result["cases"][-1]["pughUnavailableReason"]

    for row in records[:3]:
        row["outcome"]["recordedAt"] = datetime(2025, 2, 1, tzinfo=UTC).isoformat()
    for row in records:
        row["predictions"] = {}
        row["pugh_gap"] = None
    live = evaluate(records, date(2025, 1, 25), 3, recorded_live=True)
    assert live["coverage"]["calibrationByPughDirection"]["1"] == 0
    assert live["coverage"]["holdoutWithBothForecasts"] == 1


def test_exit_proxy_cost_convention():
    assert exit_return(Decimal(100), Decimal(112), 20, 10) == Decimal("11.676")
