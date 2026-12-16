"""Case-bound acquisition and audit history for the local research preview."""

import json
import logging
from datetime import UTC
from typing import Annotated, get_args
from uuid import uuid4

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.acquisition import additional, xflot
from app.api.routes.observations import get_case, now_iso
from app.db import get_db
from app.models import EvidenceItem, IpoIssue, Issuer
from app.schemas.health import ApiSchema
from app.schemas.observations import SignalCategory

router = APIRouter()
ALL = get_args(SignalCategory)
SUPPORTED = (
    "issue_terms",
    "gmp",
    "subscription_qib",
    "subscription_nii",
    "subscription_retail",
)


class RunRequest(ApiSchema):
    signal_categories: list[SignalCategory] = Field(
        default_factory=lambda: list(ALL), min_length=1
    )
    force_refresh: bool = False


def history(db, case, current=False):
    sql = "SELECT result FROM acquisition_runs WHERE case_id=:case"
    if current:
        sql += " AND issue_id IS :issue"
    rows = db.scalars(
        text(sql + " ORDER BY started DESC"), {"case": case.id, "issue": case.issue_id}
    )
    return (json.loads(row) for row in rows)


def coverage(db, case, cutoff=None):
    from datetime import datetime

    states = {}
    for run in history(db, case, True):
        if not run["finishedAt"] or (
            cutoff
            and datetime.fromisoformat(run["finishedAt"])
            > (cutoff if cutoff.tzinfo else cutoff.replace(tzinfo=UTC))
        ):
            continue
        for state in run["sourceStates"]:
            states.setdefault((state["signalCategory"], state["sourceName"]), state)
    return list(states.values())


@router.get("/cases/{case_id}/acquisition/attempts")
def attempts(
    case_id: str,
    db: Annotated[Session, Depends(get_db)],
    signal: Annotated[SignalCategory | None, Query(alias="signalCategory")] = None,
):
    case = get_case(db, case_id)
    items = [
        a
        for run in history(db, case)
        for a in run["attempts"]
        if signal is None or a["signalCategory"] == signal
    ]
    return {"items": items, "total": len(items)}


@router.get("/cases/{case_id}/acquisition/latest")
def latest(case_id: str, db: Annotated[Session, Depends(get_db)]):
    return next(history(db, get_case(db, case_id), True), None)


def acquire(db, case, request):
    run_id, started = str(uuid4()), now_iso()
    issue = db.get(IpoIssue, case.issue_id) if case.issue_id else None
    name = issue.display_name if issue else case.entered_name
    categories = list(dict.fromkeys(request.signal_categories))
    active = [c for c in categories if c in SUPPORTED and xflot.enabled()]
    attempts, results, states = [], [], []
    result = {
        "caseId": case.id,
        "startedAt": started,
        "finishedAt": None,
        "overallStatus": "not_enabled",
        "categories": results,
        "sourceStates": states,
        "attempts": attempts,
        "message": "No enabled source for requested categories.",
    }
    db.execute(
        text(
            """INSERT INTO acquisition_runs VALUES (:id,:case,:issue,:started,:result)"""
        ),
        {
            "id": run_id,
            "case": case.id,
            "issue": case.issue_id,
            "started": started,
            "result": json.dumps(result),
        },
    )

    def save():
        db.execute(
            text("UPDATE acquisition_runs SET result=:result WHERE id=:id"),
            {"result": json.dumps(result), "id": run_id},
        )

    def start(url):
        for category in active:
            attempts.append(
                {
                    "acquisitionAttemptId": str(uuid4()),
                    "sourceId": None,
                    "sourceName": xflot.CREDIT,
                    "signalCategory": category,
                    "startedAt": now_iso(),
                    "finishedAt": None,
                    "status": "failed",
                    "returnedFields": [],
                    "failureCode": "INTERRUPTED",
                    "message": url,
                }
            )
        result.update(
            overallStatus="failed",
            message="Request started. Completion pending or interrupted.",
        )
        save()

    status, message, fields, failure = "not_enabled", result["message"], {}, None
    ids = {}
    if active:
        try:
            body, url, stamp, cached = xflot.fetch(
                db,
                "",
                request.force_refresh and (not issue or active == ["issue_terms"]),
                start,
            )
            row = xflot.match(body["ipos"], name)
            if (
                row
                and issue
                and row.get("slug")
                and any(c != "issue_terms" for c in active)
            ):
                try:
                    detail = xflot.fetch(db, row["slug"], request.force_refresh, start)
                except BlockingIOError:
                    failure = "DETAIL_WAIT"
                else:
                    body, url, stamp, cached = detail
                    hit = xflot.match([body["ipo"]], name)
                    row = hit if hit and hit.get("slug") == row["slug"] else None
            if not row:
                status, message = (
                    "unavailable",
                    "No unique exact mainboard match. Check the issuer name manually.",
                )
            else:
                with db.begin_nested():
                    status, message, fields, ids = capture(
                        db, case, issue, row, active, url, stamp, body["disclaimer"]
                    )
                if failure:
                    message += " Detail lookup deferred. Retry after 65 seconds."
            if cached:
                message += " Used a cached response."
        except BlockingIOError:
            status, message = "blocked", "Provider cooldown. Retry after 65 seconds."
        except (
            OSError,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
            RecursionError,
            OverflowError,
        ) as exc:
            status, message, failure = (
                "failed",
                "Provider request or validation failed. Manual entry remains available.",
                type(exc).__name__,
            )
        result.update(
            overallStatus="unavailable" if status == "blocked" else status,
            message=message,
        )
    finished = now_iso()
    for category in categories:
        on = category in active
        state = status if on else "not_enabled"
        if state in ("partial", "conflicted") and not fields.get(category):
            state = "blocked" if failure == "DETAIL_WAIT" else "unavailable"
        note = message if on else "No enabled connector. Supply evidence manually."
        related = [a for a in attempts if a["signalCategory"] == category]
        for attempt in related:
            attempt.update(
                status="partial" if state == "conflicted" else state,
                finishedAt=finished,
                returnedFields=fields.get(category, []),
                failureCode=failure,
                message=note,
            )
        results.append(
            {
                "signalCategory": category,
                "status": state,
                "observationIds": ids.get(category, []),
                "attemptIds": [a["acquisitionAttemptId"] for a in related],
                "message": note,
                "nextAction": "Review source evidence or enter missing observations manually.",
            }
        )
        states.append(
            {
                "sourceId": None,
                "sourceName": xflot.CREDIT if category in SUPPORTED else "No source",
                "signalCategory": category,
                "accessStatus": "approved" if on else "unreviewed",
                "connectorStatus": "enabled" if on else "not_enabled",
                "latestCategoryStatus": state,
                "latestAttemptAt": related[-1]["startedAt"] if related else None,
                "latestObservedAt": None,
                "latestObservationIds": ids.get(category, []),
                "message": note,
            }
        )
    if additional.enabled() and issue:
        issuer = db.get(Issuer, issue.issuer_id)
        names = [name, issuer.legal_name if issuer else None]
        for credit, supported, endpoint in additional.SOURCES:
            requested = [category for category in categories if category in supported]
            if requested:
                add_provider(
                    db,
                    case,
                    issue,
                    names,
                    requested,
                    request.force_refresh,
                    credit,
                    endpoint,
                    result,
                    save,
                )
        if any(category["observationIds"] for category in results):
            result["overallStatus"] = "partial"
            result["message"] = (
                "Source observations saved for review. See provider states for missing or conflicting data."
            )
        elif result["overallStatus"] == "not_enabled":
            enabled_states = [
                state["latestCategoryStatus"]
                for state in states
                if state["connectorStatus"] == "enabled"
            ]
            if enabled_states:
                result["overallStatus"] = (
                    "failed" if "failed" in enabled_states else "unavailable"
                )
                result["message"] = "No observations available. Review provider states."
    result["finishedAt"] = now_iso()
    if status == "conflicted":
        result["overallStatus"] = "partial"
    save()
    db.commit()
    return result


@router.post("/cases/{case_id}/acquisition/run")
def run(case_id: str, payload: RunRequest, db: Annotated[Session, Depends(get_db)]):
    return acquire(db, get_case(db, case_id), payload)


def delayed_refresh(engine, case_id, issue_id):
    if not xflot.enabled():
        return
    with Session(engine, expire_on_commit=False) as session:
        try:
            case = get_case(session, case_id)
            if case.case_status == "active" and case.issue_id == issue_id:
                acquire(session, case, RunRequest())
        except Exception:
            logging.getLogger(__name__).exception("Deferred lookup failed")


def automatic(db, case):
    if xflot.enabled() or (additional.enabled() and case.issue_id):
        try:
            from threading import Timer

            result = acquire(db, case, RunRequest())
            if case.issue_id and any(
                c["status"] == "blocked" for c in result["categories"]
            ):
                retry = Timer(
                    66, delayed_refresh, args=(db.get_bind(), case.id, case.issue_id)
                )
                retry.daemon = True
                retry.start()
        except Exception:
            db.rollback()
            logging.getLogger(__name__).exception(
                "Acquisition failed after saving the case"
            )


def capture(
    db, case, issue, row, categories, url, stamp, disclaimer, credit=xflot.CREDIT
):
    from decimal import Decimal
    from uuid import UUID, uuid5

    from app.models import MarketObservation

    fields, ids = {}, {}
    terms = (
        "name",
        "board",
        "priceMin",
        "priceMax",
        "lotSize",
        "openDate",
        "closeDate",
        "listingDate",
    )
    selected = {
        k: row.get(k)
        for k in (
            *terms,
            "slug",
            "updatedAt",
            "lifecycle",
            "gmpDisputed",
            "subscriptionBook",
        )
    }
    if "issue_terms" in categories:
        fields["issue_terms"] = [k for k in terms if row.get(k) is not None]
    conflict = bool(
        (row.get("lifecycle") or {}).get("conflicted") or row.get("gmpDisputed")
    )
    if issue:
        for attr, key in [
            ("open_date", "openDate"),
            ("close_date", "closeDate"),
            ("listing_date", "listingDate"),
        ]:
            value = getattr(issue, attr)
            if value and row.get(key) and value != str(row[key])[:10]:
                conflict = True
        for value, key in [
            (issue.price_band_low, "priceMin"),
            (issue.price_band_high, "priceMax"),
        ]:
            if value and row.get(key) is not None and float(value) != float(row[key]):
                conflict = True
    candidates = []
    if "gmp" in categories:
        selected.update(
            {k: row.get(k) for k in ("lastGmp", "gmp", "gmpSources", "gmpSpread")}
        )
        quotes = row.get("gmp") or []
        for q in quotes:
            candidates.append(("gmp", "GMP-01", None, q.get("gmp"), q, "gmp"))
        if not quotes and row.get("lastGmp") is not None:
            candidates.append(("gmp", "GMP-01", None, row["lastGmp"], {}, "lastGmp"))
    selected["subs"] = []
    for q in row.get("subs") or []:
        segment = q.get("category")
        code = {"QIB": "DEM-01", "NII": "DEM-02", "RETAIL": "DEM-03"}.get(segment)
        if code and "subscription_" + segment.lower() in categories:
            selected["subs"].append(q)
            candidates.append(
                (
                    "subscription_" + segment.lower(),
                    code,
                    segment,
                    q.get("timesSub"),
                    q,
                    "timesSub",
                )
            )
    retrieved = xflot.timestamp(stamp)
    evidence_id = str(
        uuid5(
            UUID(case.id),
            str(case.issue_id) + url + retrieved + str(sorted(categories)),
        )
    )
    if not db.get(EvidenceItem, evidence_id):
        db.add(
            EvidenceItem(
                id=evidence_id,
                case_id=case.id,
                evidence_kind="web_page",
                title=f"{credit.split(' (')[0]} · {row['name']}"[:200],
                source_url=url,
                captured_at=retrieved,
                notes=credit
                + "\n"
                + disclaimer
                + "\n"
                + json.dumps(selected, allow_nan=False),
            )
        )
        db.flush()
        case.case_changed_since_last_run = True
    seen = set()
    for category, code, segment, value, q, key in candidates:
        if (
            type(value) not in (int, float)
            or not -1e12 < value < 1e12
            or (segment and value < 0)
        ):
            continue
        fields[category] = [key]
        if not issue or conflict:
            continue
        number = format(Decimal(str(value)), "f")
        if len(number) > 64:
            continue
        oid = str(
            uuid5(UUID(evidence_id), category + json.dumps(q, sort_keys=True) + number)
        )
        if oid in seen:
            continue
        seen.add(oid)
        ids.setdefault(category, []).append(oid)
        if db.get(MarketObservation, oid):
            continue
        db.add(
            MarketObservation(
                id=oid,
                case_id=case.id,
                evidence_id=evidence_id,
                indicator_code=code,
                signal_category=category,
                segment=segment,
                raw_value_text=str(value),
                value_numeric=number,
                currency=None if segment else "INR",
                unit="multiple" if segment else "INR/share",
                entry_method="connector",
                review_status="candidate",
                metric_definition=credit
                + " · "
                + (segment + " subscription" if segment else "Unofficial GMP")
                + " · "
                + disclaimer,
                retrieved_at=retrieved,
                recorded_at=now_iso(),
                definition_metadata_json=json.dumps(
                    {
                        "source": q.get("source"),
                        "reportedDate": q.get("observedAt"),
                        "timePrecision": "unverified",
                        "disclaimer": disclaimer,
                        "attribution": credit,
                        "providerRow": q,
                    }
                ),
            )
        )
    note = (
        "Conflicting issue or GMP data. Evidence only."
        if conflict
        else "Review source evidence. Quote times unverified."
    )
    return (
        "conflicted" if conflict else "partial",
        note + " " + credit + " " + disclaimer,
        fields,
        ids,
    )


def add_provider(
    db, case, issue, names, categories, force, credit, endpoint, result, save
):
    pending = []

    def start(url):
        for category in categories:
            attempt = {
                "acquisitionAttemptId": str(uuid4()),
                "sourceId": None,
                "sourceName": credit,
                "signalCategory": category,
                "status": "failed",
                "startedAt": now_iso(),
                "finishedAt": None,
                "returnedFields": [],
                "failureCode": "INTERRUPTED",
                "message": url,
            }
            pending.append(attempt)
            result["attempts"].append(attempt)
        save()

    fields, ids, failure = {}, {}, None
    status, message = "unavailable", "No unique matching mainboard issue in this feed."
    try:
        reply = additional.lookup(db, endpoint, names, force, start)
        if reply:
            row, url, stamp, disclaimer = reply
            with db.begin_nested():
                status, message, fields, ids = capture(
                    db, case, issue, row, categories, url, stamp, disclaimer, credit
                )
    except BlockingIOError:
        status, message, failure = "blocked", "Source refresh cooldown.", "COOLDOWN"
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
    ) as exc:
        status, message, failure = (
            "failed",
            "Provider request or validation failed.",
            type(exc).__name__,
        )

    for category in categories:
        state = status
        note = message
        if status == "partial" and category not in fields:
            state, note = (
                "unavailable",
                "Feed lacks a usable reported category multiple for this signal.",
            )
        observation_ids = ids.get(category, [])
        summary = next(
            c for c in result["categories"] if c["signalCategory"] == category
        )
        shared = summary["observationIds"] and observation_ids
        if state in ("partial", "conflicted") or (
            not summary["observationIds"]
            and summary["status"] in ("not_enabled", "unavailable")
        ):
            if summary["status"] != "conflicted":
                summary["status"] = state
            summary["message"] = note
        if shared:
            summary["message"] = (
                "Multiple providers supplied observations. Compare values only after verifying timing, upstream source and denominator."
            )
        summary["observationIds"].extend(observation_ids)
        related = [
            attempt for attempt in pending if attempt["signalCategory"] == category
        ]
        for attempt in related:
            attempt.update(
                status="partial" if state == "conflicted" else state,
                returnedFields=fields.get(category, []),
                finishedAt=now_iso(),
                failureCode=failure,
                message=attempt["message"] + " · " + note,
            )
        summary["attemptIds"].extend(
            attempt["acquisitionAttemptId"] for attempt in related
        )
        result["sourceStates"].append(
            {
                "sourceId": None,
                "sourceName": credit,
                "signalCategory": category,
                "accessStatus": "approved",
                "connectorStatus": "enabled",
                "latestCategoryStatus": state,
                "latestAttemptAt": related[-1]["startedAt"] if related else None,
                "latestObservedAt": None,
                "latestObservationIds": observation_ids,
                "message": note,
            }
        )
