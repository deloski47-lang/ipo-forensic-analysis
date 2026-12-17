"""Evidence-linked outcomes and saved listing-day backtests."""

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.acquisition.pugh import metric
from app.acquisition.xflot import normalized
from app.api.routes.pugh import LOCAL, StageEvidence, Weights, stage_window
from app.db import get_db
from app.evaluation.backtest import evaluate, exit_return
from app.models import AnalysisRun, EvidenceItem, IpoIssue, ResearchCase
from app.schemas.health import ApiSchema

router = APIRouter(tags=["listing backtests"])
Db = Annotated[Session, Depends(get_db)]
Price = Annotated[Decimal, Field(gt=0, le=10_000_000, decimal_places=4)]
Exchange = Literal["NSE", "BSE"]
ExitReference = Literal["opening", "first_5m_vwap"]


class OutcomeRequest(ApiSchema):
    evidence_id: UUID
    exchange: Exchange
    exit_reference: ExitReference
    issue_price: Price
    exit_price: Price
    opening_at: AwareDatetime
    published_at: AwareDatetime


class Sample(ApiSchema):
    analysis_run_id: UUID
    decision: StageEvidence
    outcome_id: UUID | None = None
    pugh_comparison_id: UUID | None = None


class BacktestRequest(ApiSchema):
    label: str = Field(min_length=1, max_length=160)
    stage: Literal["application", "listing_morning"]
    timeline_mode: Literal["recorded_live", "archived_replay"]
    exchange: Exchange
    exit_reference: ExitReference
    holdout_start_date: date
    cohort_description: str = Field(min_length=10, max_length=2000)
    exit_slippage_bps: int = Field(default=0, ge=0, le=1000, strict=True)
    costs_on_entry_bps: int = Field(default=0, ge=0, le=1000, strict=True)
    minimum_calibration_per_direction: int = Field(default=3, ge=3, le=100, strict=True)
    pugh_weights: Weights = Field(default_factory=Weights)
    samples: list[Sample] = Field(min_length=1, max_length=500)


@router.post("/cases/{case_id}/listing-outcomes", status_code=201)
def create_outcome(case_id: UUID, payload: OutcomeRequest, db: Db):
    case = db.get(ResearchCase, str(case_id))
    if case is None:
        raise HTTPException(404, "Case not found.")
    issue = db.get(IpoIssue, case.issue_id) if case.issue_id else None
    source = db.get(EvidenceItem, str(payload.evidence_id))
    if (
        not issue
        or case.identity_status != "confirmed"
        or issue.market_segment != "MAINBOARD"
    ):
        raise HTTPException(
            422, "Confirm the mainboard issue before saving an outcome."
        )
    if (
        not source
        or source.case_id != case.id
        or source.verification_status != "reviewed"
        or not source.source_url
    ):
        raise HTTPException(
            422,
            "Use reviewed linked evidence from this case for the issue price and exit.",
        )
    opening = payload.opening_at.astimezone(LOCAL)
    if opening.date().isoformat() != issue.listing_date or not 9 <= opening.hour < 16:
        raise HTTPException(
            422, "The opening timestamp must be on the confirmed listing date in IST."
        )
    end = opening + (
        timedelta(minutes=5)
        if payload.exit_reference == "first_5m_vwap"
        else timedelta()
    )
    now = datetime.now(UTC)
    if not end <= payload.published_at <= now:
        raise HTTPException(
            422,
            "The publication timestamp must follow the exit window and cannot be in the future.",
        )
    for bound, invalid in (
        (issue.price_band_low, lambda price: payload.issue_price < price),
        (issue.price_band_high, lambda price: payload.issue_price > price),
    ):
        if bound is not None and invalid(Decimal(bound)):
            raise HTTPException(
                422, "The issue price is outside the confirmed price band."
            )
    if source.published_at and payload.published_at < datetime.fromisoformat(
        source.published_at
    ):
        raise HTTPException(
            422, "Outcome publication cannot precede the linked evidence publication."
        )
    result = payload.model_dump(mode="json", by_alias=True)
    result.update(
        outcomeId=str(uuid4()),
        caseId=case.id,
        issueId=issue.id,
        listingDate=issue.listing_date,
        sourceUrl=source.source_url,
        exitWindowEndAt=end.isoformat(),
        recordedAt=now.isoformat(),
    )
    db.execute(
        text(
            "INSERT INTO listing_outcomes (id,case_id,recorded_at,snapshot) VALUES (:id,:case,:at,:data)"
        ),
        {
            "id": result["outcomeId"],
            "case": case.id,
            "at": result["recordedAt"],
            "data": json.dumps(result),
        },
    )
    db.commit()
    return result


@router.get("/cases/{case_id}/listing-outcomes")
def case_outcomes(case_id: UUID, db: Db):
    if db.get(ResearchCase, str(case_id)) is None:
        raise HTTPException(404, "Case not found.")
    rows = db.scalars(
        text(
            "SELECT snapshot FROM listing_outcomes WHERE case_id=:id ORDER BY recorded_at DESC"
        ),
        {"id": str(case_id)},
    )
    return {"items": [json.loads(row) for row in rows]}


def outcome_for(db, sample, run, issue, cutoff, payload):
    if sample.outcome_id is None:
        return None
    raw = db.scalar(
        text("SELECT snapshot FROM listing_outcomes WHERE id=:id"),
        {"id": str(sample.outcome_id)},
    )
    if raw is None:
        raise HTTPException(404, "Listing outcome not found.")
    outcome = json.loads(raw)
    if (
        outcome["caseId"],
        outcome["issueId"],
        outcome["exchange"],
        outcome["exitReference"],
    ) != (run.case_id, issue["issueId"], payload.exchange, payload.exit_reference):
        raise HTTPException(
            422,
            "Outcome must match the saved IPO, exchange, and requested exit reference.",
        )
    opening = datetime.fromisoformat(outcome["openingAt"])
    if cutoff >= opening or sample.decision.decision_deadline_at > opening:
        raise HTTPException(
            422,
            "The decision cutoff and deadline must precede or end at the documented open.",
        )
    return outcome


def pugh_for(db, sample, run, payload):
    if sample.pugh_comparison_id is None:
        return None, None
    raw = db.scalar(
        text("SELECT snapshot FROM pugh_comparisons WHERE id=:id"),
        {"id": str(sample.pugh_comparison_id)},
    )
    if raw is None:
        raise HTTPException(404, "Pugh comparison not found.")
    comparison = json.loads(raw)
    candidate = comparison["candidate"]
    stage_evidence = candidate["stageEvidence"]
    weights = {row["criterion"]: row["weight"] for row in comparison["criteria"]}
    if (
        comparison["version"] != "pugh-v1"
        or comparison["stage"] != payload.stage
        or candidate["runId"] != run.id
        or candidate["inputHash"] != run.input_snapshot_hash
        or weights != payload.pugh_weights.model_dump()
        or stage_evidence["evidenceId"] != str(sample.decision.evidence_id)
        or datetime.fromisoformat(stage_evidence["decisionDeadlineAt"])
        != sample.decision.decision_deadline_at
    ):
        raise HTTPException(
            422,
            "Pugh comparison must match the saved run, decision evidence, stage and cohort weights.",
        )
    if (
        payload.timeline_mode == "recorded_live"
        and datetime.fromisoformat(comparison["createdAt"])
        > sample.decision.decision_deadline_at
    ):
        return None, "Pugh comparison was saved after the decision deadline."
    return comparison["weightedScore"], None


def make_record(db, sample, payload):
    run = db.get(AnalysisRun, str(sample.analysis_run_id))
    if not run or run.run_status == "failed":
        raise HTTPException(404, "Usable saved analysis run not found.")
    snapshot = json.loads(run.input_snapshot_json)
    issue = snapshot["issue"]
    if issue["marketSegment"] != "MAINBOARD" or not issue.get("listingDate"):
        raise HTTPException(422, "Each IPO needs a documented mainboard listing date.")
    cutoff, _ = stage_window(run, snapshot, sample.decision, payload.stage)
    listing_date = date.fromisoformat(issue["listingDate"])
    if cutoff.astimezone(LOCAL).date() > listing_date or (
        payload.stage == "application"
        and cutoff.astimezone(LOCAL).date() == listing_date
    ):
        raise HTTPException(422, "The application date must precede listing.")
    gmp, gap = metric(snapshot, "gmp")
    outcome = outcome_for(db, sample, run, issue, cutoff, payload)
    score, pugh_gap = pugh_for(db, sample, run, payload)
    costs = (payload.exit_slippage_bps, payload.costs_on_entry_bps)
    actual = (
        exit_return(
            Decimal(outcome["issuePrice"]), Decimal(outcome["exitPrice"]), *costs
        )
        if outcome
        else None
    )
    gmp_percent = Decimal(gmp["value"]) if gmp else None
    predicted = exit_return(Decimal(100), 100 + gmp_percent, *costs) if gmp else None
    excluded = gap if gmp is None else None
    if outcome is None:
        excluded = (
            "No matching listing outcome supplied."
            if excluded is None
            else excluded + " No matching listing outcome supplied."
        )
    if predicted is not None and gmp_percent <= -100:
        excluded = "GMP implied a nonpositive exit price."
    if payload.timeline_mode == "recorded_live" and (
        not run.finished_at
        or datetime.fromisoformat(run.finished_at)
        > sample.decision.decision_deadline_at
    ):
        excluded = "Analysis run was saved after the decision deadline."
    return {
        "run_id": run.id,
        "case_id": run.case_id,
        "input_hash": run.input_snapshot_hash,
        "issuer": issue["issuerLegalName"],
        "listing_date": listing_date,
        "cutoff": cutoff,
        "deadline": sample.decision.decision_deadline_at,
        "deadline_evidence_id": str(sample.decision.evidence_id),
        "gmp_percent": gmp_percent,
        "gmp_evidence": gmp["evidence"] if gmp else [],
        "gmp_forecast": predicted,
        "actual": actual,
        "predictions": {},
        "pugh_score": score,
        "pugh_id": str(sample.pugh_comparison_id)
        if sample.pugh_comparison_id
        else None,
        "outcome": outcome,
        "exclusion": excluded,
        "pugh_gap": pugh_gap,
    }


@router.post("/listing-backtests", status_code=201)
def create_backtest(payload: BacktestRequest, db: Db):
    records = sorted(
        (make_record(db, sample, payload) for sample in payload.samples),
        key=lambda row: (row["listing_date"], row["cutoff"], row["run_id"]),
    )
    if len({normalized(row["issuer"]) for row in records}) != len(records):
        raise HTTPException(422, "Submit only one saved run per issuer for this stage.")
    result = evaluate(
        records,
        payload.holdout_start_date,
        payload.minimum_calibration_per_direction,
        recorded_live=payload.timeline_mode == "recorded_live",
    )
    result.update(
        backtestId=str(uuid4()),
        recordedAt=datetime.now(UTC).isoformat(),
        protocol=payload.model_dump(mode="json", by_alias=True),
    )
    if payload.timeline_mode == "archived_replay":
        result["timelineLimitation"] = (
            "Archived inputs and retrospective cohort selection can contain hindsight. Validate on a forward-captured cohort."
        )
    canonical = json.dumps(
        result, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    result["reportSha256"] = hashlib.sha256(canonical.encode("utf8")).hexdigest()
    db.execute(
        text(
            "INSERT INTO listing_backtests (id,recorded_at,snapshot) VALUES (:id,:at,:data)"
        ),
        {
            "id": result["backtestId"],
            "at": result["recordedAt"],
            "data": json.dumps(result),
        },
    )
    db.commit()
    return result


@router.get("/listing-backtests/{backtest_id}")
def get_backtest(backtest_id: UUID, db: Db):
    saved = db.scalar(
        text("SELECT snapshot FROM listing_backtests WHERE id=:id"),
        {"id": str(backtest_id)},
    )
    if not saved:
        raise HTTPException(404, "Backtest not found.")
    return json.loads(saved)


@router.get("/listing-backtests")
def list_backtests(db: Db, limit: Annotated[int, Field(ge=1, le=100)] = 20):
    rows = db.scalars(
        text(
            "SELECT snapshot FROM listing_backtests ORDER BY recorded_at DESC LIMIT :limit"
        ),
        {"limit": limit},
    )
    items = []
    for snapshot in rows:
        report = json.loads(snapshot)
        items.append(
            {
                key: report[key]
                for key in (
                    "backtestId",
                    "recordedAt",
                    "status",
                    "coverage",
                    "reportSha256",
                )
            }
            | {
                "label": report["protocol"]["label"],
                "stage": report["protocol"]["stage"],
            }
        )
    return {"items": items}
