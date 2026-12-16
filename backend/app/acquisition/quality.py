"""Point-in-time eligibility for the four listing signals."""

import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from app.models import MarketObservation

SIGNALS = ("gmp", "subscription_qib", "subscription_nii", "subscription_retail")
MAX_AGE = {
    "gmp": timedelta(hours=24),
    **{signal: timedelta(hours=48) for signal in SIGNALS[1:]},
}


def timestamp(raw: str | None) -> datetime | None:
    try:
        value = datetime.fromisoformat(raw) if raw else None
        return value if value and value.tzinfo else None
    except ValueError:
        return None


def assess(observations: list[MarketObservation], cutoff: datetime) -> dict:
    rows = []
    comparable = defaultdict(list)
    for item in observations:
        signal = item.signal_category
        if signal not in SIGNALS:
            continue
        recorded, observed, published, retrieved, reviewed = map(
            timestamp,
            (
                item.recorded_at,
                item.observed_at,
                item.published_at,
                item.retrieved_at,
                item.reviewed_at,
            ),
        )
        if recorded and recorded > cutoff:
            continue
        reasons = []
        if not recorded or not observed:
            reasons.append("timestamp_unknown")
        if any(
            value and value > cutoff
            for value in (observed, published, retrieved, reviewed)
        ):
            reasons.append("after_cutoff")
        if observed and any(
            value and observed > value for value in (published, retrieved, recorded)
        ):
            reasons.append("timestamp_order")
        if (published and retrieved and published > retrieved) or (
            retrieved and recorded and retrieved > recorded
        ):
            reasons.append("timestamp_order")
        if observed and cutoff - observed > MAX_AGE[signal]:
            reasons.append("stale")
        status = item.review_status if reviewed and reviewed <= cutoff else "unreviewed"
        if status != "accepted":
            reasons.append(status)
        try:
            number = (
                Decimal(item.value_numeric) if item.value_numeric is not None else None
            )
        except InvalidOperation:
            number = None
        valid = (
            number is not None
            and number.is_finite()
            and (signal == "gmp" or number >= 0)
        )
        if not valid:
            reasons.append("missing_or_invalid_value")
        unit = (item.unit or "").strip().lower()
        if signal == "gmp":
            if unit != "inr/share" or (item.currency or "").upper() != "INR":
                reasons.append("unit_unverified")
        elif unit != "multiple":
            reasons.append("unit_unverified")
        metadata = json.loads(item.definition_metadata_json)
        source_row = metadata.get("providerRow") or {}
        if (
            signal != "gmp"
            and item.entry_method == "connector"
            and source_row.get("denominatorChecked") is not True
        ):
            reasons.append("denominator_unchecked")
        row = {
            "observationId": item.id,
            "signalCategory": signal,
            "observedAt": item.observed_at,
            "evidenceId": item.evidence_id,
            "value": item.value_numeric,
            "unit": item.unit,
            "reasons": reasons,
        }
        rows.append(row)
        if (
            valid
            and observed
            and not any(
                reason in reasons
                for reason in (
                    "after_cutoff",
                    "timestamp_order",
                    "timestamp_unknown",
                    "unit_unverified",
                    "rejected",
                    "superseded",
                )
            )
        ):
            comparable[(signal, observed, unit)].append((number, row))

    # A same-time difference needs review even when the sources use different definitions.
    # Never average observations or treat equal values as independent confirmation.
    for group in comparable.values():
        if len({value for value, _ in group}) > 1:
            for _, row in group:
                row["reasons"].append("same_time_disagreement")

    counts = Counter()
    for row in rows:
        row["reasons"] = list(dict.fromkeys(row["reasons"]))
        row["eligible"] = not row["reasons"]
        if row["eligible"]:
            counts[row["signalCategory"]] += 1
    present = {row["signalCategory"] for row in rows}
    return {
        "informationCutoffAt": cutoff.isoformat(),
        "observations": rows,
        "signals": [
            {
                "signalCategory": signal,
                "maxAgeHours": int(MAX_AGE[signal].total_seconds() / 3600),
                "eligibleCount": counts[signal],
                "status": "usable"
                if counts[signal]
                else ("held_back" if signal in present else "missing"),
            }
            for signal in SIGNALS
        ],
    }
