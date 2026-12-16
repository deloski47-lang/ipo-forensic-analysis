from app.acquisition.cross_signals import compare


def signal(key, start, end, direction):
    return {
        "signalCategory": key,
        "trend": {
            "previousObservedAt": f"2026-12-16T{start}:00Z",
            "observedAt": f"2026-12-16T{end}:00Z",
            "direction": direction,
            "observationIds": [key],
        },
    }


def test_directional_checks_require_overlapping_windows():
    gmp = signal("gmp", "12:00", "13:00", "falling")
    qib = signal("subscription_qib", "12:10", "13:10", "rising")
    finding = compare(gmp, qib)
    assert finding["status"] == "divergent"
    assert finding["inputs"][1]["observationIds"] == ["subscription_qib"]
    assert (
        compare(gmp, signal("subscription_qib", "12:10", "13:10", "flat"))["status"]
        == "neutral"
    )
    assert (
        compare(gmp, signal("subscription_qib", "12:45", "13:45", "rising"))["status"]
        == "unavailable"
    )
