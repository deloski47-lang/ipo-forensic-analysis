"""Deterministic listing indicators computed from eligible observations."""

import json
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation, localcontext

from app.acquisition.cross_signals import evaluate
from app.acquisition.quality import SIGNALS, assess, timestamp
from app.models import IpoIssue, MarketObservation


def display(value: Decimal) -> str:
    return format(value.normalize(), "f")


def series_key(item: MarketObservation) -> tuple:
    metadata = json.loads(item.definition_metadata_json)
    publisher = metadata.get("publisher")
    # Across separate artifacts, require a publisher and an explicit stable definition.
    basis = metadata.get("comparisonBasis")
    if (
        isinstance(publisher, str)
        and publisher.strip()
        and isinstance(basis, str)
        and basis.strip()
    ):
        return ("publisher", publisher.strip().casefold(), basis.strip().casefold())
    return ("evidence", item.evidence_id, item.metric_definition.strip().casefold())


def latest_summary(points: list[MarketObservation]) -> dict | None:
    if not points:
        return None
    latest = max(timestamp(item.observed_at) for item in points)
    matches = sorted(
        (item for item in points if timestamp(item.observed_at) == latest),
        key=lambda item: item.id,
    )
    return {
        "observedAt": latest.isoformat(),
        "value": display(Decimal(matches[0].value_numeric)),
        "observationIds": [item.id for item in matches],
        "evidenceIds": sorted({item.evidence_id for item in matches}),
    }


def movement(points: list[MarketObservation]) -> tuple[dict | None, str | None]:
    series = defaultdict(dict)
    for item in sorted(points, key=lambda item: item.id):
        series[series_key(item)].setdefault(timestamp(item.observed_at), item)
    latest = max((timestamp(item.observed_at) for item in points), default=None)
    candidates = [
        sorted(group.items())
        for group in series.values()
        if latest in group and len(group) > 1
    ]
    if len(candidates) != 1:
        return (
            None,
            "multiple_comparable_series"
            if candidates
            else "need_two_distinct_times_in_latest_series",
        )
    points = candidates[0]
    periods = [Decimal(item.value_numeric) for _, item in points]
    previous, current = periods[-2:]
    change = current - previous
    result = {
        "observationIds": [item.id for _, item in points],
        "previousObservedAt": points[-2][0].isoformat(),
        "observedAt": points[-1][0].isoformat(),
        "previousValue": display(previous),
        "absoluteChange": display(change),
        "direction": "rising" if change > 0 else ("falling" if change < 0 else "flat"),
        "range": display(max(periods) - min(periods)),
    }
    if (points[-1][0] - points[-2][0]).total_seconds() >= 60:
        recent_hours = (
            Decimal(str((points[-1][0] - points[-2][0]).total_seconds())) / 3600
        )
        recent_rate = change / recent_hours
        result["changePerHour"] = display(recent_rate.quantize(Decimal("0.01")))
        if len(points) >= 3 and (points[-2][0] - points[-3][0]).total_seconds() >= 60:
            earlier_hours = (
                Decimal(str((points[-2][0] - points[-3][0]).total_seconds())) / 3600
            )
            earlier_rate = (previous - periods[-3]) / earlier_hours
            result["changeInHourlyRate"] = display(
                (recent_rate - earlier_rate).quantize(Decimal("0.01"))
            )
    return result, None


def calculate(
    observations: list[MarketObservation], cutoff: datetime, issue: IpoIssue | None
) -> dict:
    quality = assess(observations, cutoff)
    eligible = {
        row["observationId"] for row in quality["observations"] if row["eligible"]
    }
    groups = defaultdict(list)
    for observation in observations:
        if observation.id in eligible:
            groups[observation.signal_category].append(observation)

    signals = []
    with localcontext() as context:
        context.prec = 160
        for code, signal in zip(
            ("GMP-01", "DEM-01", "DEM-02", "DEM-03"), SIGNALS, strict=True
        ):
            points = groups[signal]
            latest = latest_summary(points)
            trend, reason = movement(points)
            if trend and signal != "gmp":
                previous = Decimal(trend["previousValue"])
                trend["relativeChangePercent"] = (
                    display(
                        (Decimal(trend["absoluteChange"]) * 100 / previous).quantize(
                            Decimal("0.01")
                        )
                    )
                    if previous > 0
                    else None
                )
            signals.append(
                {
                    "indicatorCode": code,
                    "signalCategory": signal,
                    "unit": "INR/share" if signal == "gmp" else "multiple",
                    "latest": latest,
                    "trend": trend,
                    "trendUnavailableReason": reason,
                }
            )
        implied = None
        gmp = signals[0]["latest"]
        if (
            gmp
            and issue
            and timestamp(issue.created_at)
            and timestamp(issue.created_at) <= cutoff
        ):
            try:
                price = Decimal(issue.price_band_high or "")
            except InvalidOperation:
                price = Decimal(0)
            if price.is_finite() and Decimal("0.01") <= price <= Decimal("1e12"):
                implied = {
                    "indicatorCode": "GMP-06",
                    "percent": display(
                        (Decimal(gmp["value"]) * 100 / price).quantize(Decimal("0.01"))
                    ),
                    "referencePrice": display(price),
                    "referenceBasis": "upper_end_of_confirmed_price_band",
                    "observationIds": gmp["observationIds"],
                }

    return {
        "version": "listing-indicators-v1",
        "informationCutoffAt": cutoff.isoformat(),
        "signals": signals,
        "crossSignals": evaluate(signals),
        "gmpImpliedPremium": implied,
        "qualitySummary": quality["signals"],
    }
