"""Compare directional changes over comparable observation windows."""

from datetime import datetime, timedelta

MAX_ENDPOINT_GAP = timedelta(hours=1)
LABELS = {
    "gmp": "GMP",
    "subscription_qib": "QIB",
    "subscription_nii": "NII",
    "subscription_retail": "retail",
}


def compare(left: dict, right: dict) -> dict:
    left_key, right_key = left["signalCategory"], right["signalCategory"]
    pair = f"{LABELS[left_key]} and {LABELS[right_key]}"
    finding = {
        "signals": [left_key, right_key],
        "status": "unavailable",
        "message": f"{pair} need comparable trends on both sides.",
        "inputs": [],
    }
    first, second = left["trend"], right["trend"]
    if first is None or second is None:
        return finding
    for key, trend in ((left_key, first), (right_key, second)):
        finding["inputs"].append({"signalCategory": key, **trend})
    first_start, first_end = (
        datetime.fromisoformat(first[k]) for k in ("previousObservedAt", "observedAt")
    )
    second_start, second_end = (
        datetime.fromisoformat(second[k]) for k in ("previousObservedAt", "observedAt")
    )
    overlap = min(first_end, second_end) - max(first_start, second_start)
    longer = max(first_end - first_start, second_end - second_start)
    if (
        overlap * 2 < longer
        or abs(first_end - second_end) > MAX_ENDPOINT_GAP
        or abs(first_start - second_start) > MAX_ENDPOINT_GAP
    ):
        finding["message"] = f"{pair} moved over different time windows."
        return finding
    first_direction, second_direction = first["direction"], second["direction"]
    if "flat" in (first_direction, second_direction):
        status = "neutral"
    elif first_direction == second_direction:
        status = "aligned"
    else:
        status = "divergent"
    finding.update(
        status=status,
        message=f"{LABELS[left_key]} {first_direction} and {LABELS[right_key]} {second_direction} over comparable time windows.",
    )
    return finding


def evaluate(signals: list[dict]) -> dict:
    gmp, qib, nii, retail = signals
    return {
        "version": "cross-signals-v1",
        "findings": [
            compare(left, right)
            for left, right in (
                (gmp, qib),
                (gmp, nii),
                (gmp, retail),
                (qib, nii),
                (qib, retail),
            )
        ],
    }
