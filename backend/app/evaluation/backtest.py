"""Chronological holdout evaluation with a frozen calibration split."""

from collections import defaultdict
from decimal import Decimal

from app.acquisition.quality import timestamp

D = Decimal
ZERO = D(0)
HUNDRED = D(100)
BPS = D(10000)
SURPRISE = D(5)
LOW_GMP = D(5)
HIGH_GMP = D(15)


def output(value):
    return str(value.quantize(D("0.0001"))) if value is not None else None


def mean(values):
    return sum(values, ZERO) / len(values) if values else None


def sign(value):
    return (value > 0) - (value < 0)


def exit_return(entry, exit_price, slippage_bps, cost_bps):
    """Net per-share return, using bps slippage on exit and bps costs on entry."""
    return (exit_price * (1 - D(slippage_bps) / BPS) / entry - 1) * HUNDRED - D(
        cost_bps
    ) / 100


def metrics(rows, field):
    pairs = [
        (row, row["predictions"][field]) for row in rows if field in row["predictions"]
    ]
    errors = [prediction - row["actual"] for row, prediction in pairs]
    downside = [(row, prediction) for row, prediction in pairs if row["actual"] < ZERO]
    return {
        "count": len(pairs),
        "meanAbsoluteErrorPp": output(mean([abs(error) for error in errors])),
        "meanSignedErrorPp": output(mean(errors)),
        "losses": len(downside),
        "lossesMissed": sum(prediction >= ZERO for _, prediction in downside),
    }


def surprise_metrics(rows, field, upside):
    eligible = [
        (row, row["predictions"][field])
        for row in rows
        if field in row["predictions"]
        and (
            row["gmp_percent"] <= LOW_GMP if upside else row["gmp_percent"] >= HIGH_GMP
        )
    ]

    def event(net_return, benchmark):
        residual = net_return - benchmark
        return residual >= SURPRISE if upside else residual <= -SURPRISE

    actual = predicted = hits = 0
    for row, prediction in eligible:
        observed = event(row["actual"], row["gmp_forecast"])
        called = event(prediction, row["gmp_forecast"])
        actual += observed
        predicted += called
        hits += observed and called
    return {
        "count": len(eligible),
        "events": actual,
        "flagged": predicted,
        "hits": hits,
        "precision": output(D(hits) / predicted if predicted else None),
        "recall": output(D(hits) / actual if actual else None),
    }


def evaluate(records, split_date, minimum_group, recorded_live=False):
    """Train on earlier listings whose labels were available before the first holdout decision."""
    holdout = [row for row in records if row["listing_date"] >= split_date]
    first_decision = min((row["cutoff"] for row in holdout), default=None)
    calibration, residuals = [], defaultdict(list)
    for row in records:
        row["partition"] = (
            "holdout" if row["listing_date"] >= split_date else "calibration"
        )
        if row["partition"] == "holdout" or row["exclusion"]:
            continue
        available = timestamp(row["outcome"]["publishedAt"])
        if recorded_live:
            available = max(available, timestamp(row["outcome"]["recordedAt"]))
        if first_decision is None or available >= first_decision:
            row["exclusion"] = (
                "Calibration outcome was not available before the first holdout decision."
            )
            continue
        if row["pugh_score"] is not None:
            residual = row["actual"] - row["gmp_forecast"]
            calibration.append(residual)
            residuals[sign(row["pugh_score"])].append(residual)

    for row in holdout:
        if row["exclusion"]:
            continue
        row["predictions"]["gmp"] = row["gmp_forecast"]
        if row["pugh_score"] is None:
            row["pugh_gap"] = row.get("pugh_gap") or "No complete Pugh comparison."
            continue
        group = residuals[sign(row["pugh_score"])]
        if len(group) < minimum_group:
            row["pugh_gap"] = (
                "Too few earlier calibration cases in this Pugh direction."
            )
            continue
        row["predictions"]["calibratedGmp"] = row["gmp_forecast"] + mean(calibration)
        row["predictions"]["gmpPlusPugh"] = row["gmp_forecast"] + mean(group)

    paired = [row for row in holdout if "gmpPlusPugh" in row["predictions"]]
    all_gmp = metrics(holdout, "gmp")
    paired_metrics = {
        key: metrics(paired, key) for key in ("gmp", "calibratedGmp", "gmpPlusPugh")
    }
    surprises = {}
    for label, upside in (("lowGmpUpside", True), ("highGmpDisappointment", False)):
        surprises[label] = {
            key: surprise_metrics(paired, key, upside)
            for key in ("gmp", "calibratedGmp", "gmpPlusPugh")
        }

    return {
        "version": "listing-backtest-v1",
        "status": "paired_results"
        if paired
        else ("gmp_only" if all_gmp["count"] else "insufficient_data"),
        "coverage": {
            "totalSubmitted": len(records),
            "calibrationSubmitted": len(records) - len(holdout),
            "calibrationWithGmpOutcomeAndPugh": len(calibration),
            "holdoutSubmitted": len(holdout),
            "holdoutWithGmpAndOutcome": all_gmp["count"],
            "holdoutWithBothForecasts": len(paired),
            "pairedShareOfGmpHoldout": output(
                D(len(paired)) / all_gmp["count"] if all_gmp["count"] else None
            ),
            "calibrationByPughDirection": {
                str(direction): len(residuals[direction]) for direction in (-1, 0, 1)
            },
        },
        "firstHoldoutCutoffAt": first_decision.isoformat() if first_decision else None,
        "calibrationResidualsPp": {
            str(direction): output(mean(residuals[direction]))
            if len(residuals[direction]) >= minimum_group
            else None
            for direction in (-1, 0, 1)
        },
        "gmpAllEligibleHoldout": all_gmp,
        "pairedHoldout": paired_metrics,
        "pairedSurprises": surprises,
        "cases": [
            {
                "runId": row["run_id"],
                "caseId": row["case_id"],
                "inputHash": row["input_hash"],
                "issuer": row["issuer"],
                "listingDate": row["listing_date"].isoformat(),
                "cutoffAt": row["cutoff"].isoformat(),
                "deadlineAt": row["deadline"].isoformat(),
                "deadlineEvidenceId": row["deadline_evidence_id"],
                "partition": row["partition"],
                "gmpEvidence": row["gmp_evidence"],
                "outcome": row["outcome"],
                "pughComparisonId": row["pugh_id"],
                "pughScore": row["pugh_score"],
                "gmpPercent": output(row["gmp_percent"]),
                "actualNetPercent": output(row["actual"]),
                "forecastNetPercent": {
                    key: output(value) for key, value in row["predictions"].items()
                },
                "excludedReason": row["exclusion"],
                "pughUnavailableReason": row.get("pugh_gap"),
            }
            for row in records
        ],
    }
