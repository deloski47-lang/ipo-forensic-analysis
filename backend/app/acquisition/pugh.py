"""Evidence-gated Pugh comparison against one saved mainboard IPO."""

from decimal import Decimal
from itertools import product

CRITERIA = (
    ("gmp", "GMP implied premium", "percentage points", Decimal(1)),
    ("qib", "QIB subscription", "multiple", Decimal("0.5")),
)


def metric(snapshot, criterion):
    indicators = snapshot.get("listingIndicators") or {}
    if criterion == "gmp":
        value = indicators.get("gmpImpliedPremium")
        if value is None:
            return None, "No eligible GMP with a confirmed price reference."
        amount, ids = value["percent"], value["observationIds"]
        basis = value["referenceBasis"]
    else:
        qib = next(
            (
                s
                for s in indicators.get("signals", [])
                if s["signalCategory"] == "subscription_qib"
            ),
            {},
        )
        value = qib.get("latest")
        if value is None:
            return None, "No eligible QIB observation."
        amount, ids = value["value"], value["observationIds"]
        basis = None
    observations = {
        row["observationId"]: row for row in snapshot.get("observations", [])
    }
    evidence = {row["evidenceId"]: row for row in snapshot.get("evidence", [])}
    links, bases = [], set()
    for key in ids:
        row = observations.get(key, {})
        source = evidence.get(row.get("evidenceId"), {})
        if source.get("verificationStatus") != "reviewed" or not source.get(
            "sourceUrl"
        ):
            continue
        metadata = row.get("definitionMetadata") or {}
        provider = metadata.get("providerRow") or {}
        if criterion == "qib":
            denominator = metadata.get("denominatorShares")
            reference = metadata.get("comparisonBasis")
            if provider.get("denominatorChecked") is True:
                denominator = provider.get("offered")
                venue = provider.get("venue")
                reference = (
                    f"ipos.markets:{venue}:qib-offered-shares" if venue else None
                )
            if (
                type(denominator) is not int
                or denominator <= 0
                or not isinstance(reference, str)
                or not reference.strip()
            ):
                continue
            bases.add(reference.strip().casefold())
        links.append(
            {
                "observationId": key,
                "evidenceId": source["evidenceId"],
                "sourceUrl": source["sourceUrl"],
                "observedAt": row["observedAt"],
                "denominatorShares": denominator if criterion == "qib" else None,
            }
        )
    if not links:
        return (
            None,
            "Reviewed source link required; QIB also requires a documented category denominator and basis.",
        )
    if criterion == "qib":
        if len(bases) != 1:
            return None, "QIB observations use different denominator definitions."
        basis = bases.pop()
    return {"value": amount, "basis": basis, "evidence": links}, None


def context(snapshot):
    indicators = snapshot.get("listingIndicators") or {}
    return {
        "subscription": [
            {"signalCategory": item["signalCategory"], "latest": item["latest"]}
            for item in indicators.get("signals", [])
            if item["signalCategory"] in ("subscription_nii", "subscription_retail")
        ],
        "crossSignals": [
            {key: finding[key] for key in ("signals", "status", "message")}
            for finding in (indicators.get("crossSignals") or {}).get("findings", [])
        ],
    }


def compare(candidate, baseline, weights):
    rows, votes = [], []
    for key, label, unit, tolerance in CRITERIA:
        left, left_gap = metric(candidate, key)
        right, right_gap = metric(baseline, key)
        vote = None
        delta = None
        reasons = [
            f"{side}: {gap}"
            for side, gap in (("Candidate", left_gap), ("Baseline", right_gap))
            if gap
        ]
        if left and right:
            if left["basis"] != right["basis"]:
                reasons.append("The two observations use different definitions.")
            else:
                delta = Decimal(left["value"]) - Decimal(right["value"])
                vote = 0 if abs(delta) <= tolerance else (1 if delta > 0 else -1)
                votes.append((vote, Decimal(weights[key])))
        rows.append(
            {
                "criterion": key,
                "label": label,
                "unit": unit,
                "weight": weights[key],
                "similarWithin": str(tolerance),
                "candidate": left,
                "baseline": right,
                "difference": str(delta) if delta is not None else None,
                "rating": {1: "better", 0: "similar", -1: "worse", None: "unavailable"}[
                    vote
                ],
                "reasons": reasons,
            }
        )
    compared = sum((weight for _, weight in votes), Decimal(0))
    total = sum(weights.values())
    score, sensitivity = None, None
    if compared == total:
        score = int(sum(vote * weight for vote, weight in votes))
        ranges = [
            tuple(weight * factor for factor in (Decimal(".75"), Decimal("1.25")))
            for _, weight in votes
        ]
        outcomes = [
            sum(vote * weight for (vote, _), weight in zip(votes, combo, strict=True))
            for combo in product(*ranges)
        ]
        low, high = min(outcomes), max(outcomes)
        sensitivity = {
            "minimum": str(low),
            "maximum": str(high),
            "stableDirection": low > 0 or high < 0 or low == high == 0,
        }
    return {
        "version": "pugh-v1",
        "criteria": rows,
        "weightedScore": score,
        "coverage": {
            "comparableCriteria": len(votes),
            "totalCriteria": len(rows),
            "comparableWeight": int(compared),
            "totalWeight": total,
        },
        "weightSensitivity": sensitivity,
        "unscoredContext": {
            "candidate": context(candidate),
            "baseline": context(baseline),
        },
    }
