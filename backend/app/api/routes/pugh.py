"""Compare and retrieve immutable, stage-matched IPO research snapshots."""

import json
from datetime import UTC, datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.acquisition.pugh import compare
from app.acquisition.xflot import normalized
from app.db import get_db
from app.models import AnalysisRun
from app.schemas.health import ApiSchema

router = APIRouter()
LOCAL = timezone(timedelta(hours=5, minutes=30))
Db = Annotated[Session, Depends(get_db)]
Weight = Annotated[int, Field(ge=1, le=10, strict=True)]


class Weights(ApiSchema):
    gmp: Weight = 1
    qib: Weight = 1


class StageEvidence(ApiSchema):
    decision_deadline_at: AwareDatetime
    evidence_id: UUID


class CompareRequest(ApiSchema):
    candidate_run_id: UUID
    baseline_run_id: UUID
    stage: Literal["application", "listing_morning"]
    candidate_stage: StageEvidence
    baseline_stage: StageEvidence
    cohort_rationale: str = Field(min_length=10, max_length=2000)
    weights: Weights = Field(default_factory=Weights)


def stage_window(run, snapshot, selection, stage):
    cutoff = datetime.fromisoformat(run.information_cutoff_at)
    deadline = selection.decision_deadline_at.astimezone(LOCAL)
    date_key = "closeDate" if stage == "application" else "listingDate"
    issue_date = snapshot["issue"].get(date_key)
    if (
        not cutoff.tzinfo
        or not issue_date
        or deadline.date().isoformat() != issue_date
        or cutoff.astimezone(LOCAL).date().isoformat() != issue_date
        or cutoff >= deadline
        or (stage == "listing_morning" and deadline.hour >= 12)
    ):
        raise HTTPException(
            422,
            "Both cutoffs must be on the saved stage date before the cited local deadline.",
        )
    source = next(
        (
            item
            for item in snapshot.get("evidence", [])
            if item.get("evidenceId") == str(selection.evidence_id)
        ),
        None,
    )
    if (
        not source
        or source.get("verificationStatus") != "reviewed"
        or not source.get("sourceUrl")
    ):
        raise HTTPException(
            422, "Supply reviewed, linked deadline evidence from each saved run."
        )
    return cutoff, deadline - cutoff


@router.post("/pugh-comparisons", status_code=201)
def create_comparison(payload: CompareRequest, db: Db):
    candidate_run = db.get(AnalysisRun, str(payload.candidate_run_id))
    baseline_run = db.get(AnalysisRun, str(payload.baseline_run_id))
    if (
        not candidate_run
        or not baseline_run
        or any(run.run_status == "failed" for run in (candidate_run, baseline_run))
    ):
        raise HTTPException(404, "Two usable saved analysis runs are required.")
    candidate = json.loads(candidate_run.input_snapshot_json)
    baseline = json.loads(baseline_run.input_snapshot_json)
    issues = candidate["issue"], baseline["issue"]
    if (
        candidate_run.case_id == baseline_run.case_id
        or normalized(issues[0]["issuerLegalName"])
        == normalized(issues[1]["issuerLegalName"])
        or any(issue.get("marketSegment") != "MAINBOARD" for issue in issues)
    ):
        raise HTTPException(
            422, "Pick a different Indian mainboard issuer for the baseline."
        )
    candidate_cutoff, candidate_lead = stage_window(
        candidate_run, candidate, payload.candidate_stage, payload.stage
    )
    baseline_cutoff, baseline_lead = stage_window(
        baseline_run, baseline, payload.baseline_stage, payload.stage
    )
    if baseline_cutoff >= candidate_cutoff or abs(
        candidate_lead - baseline_lead
    ) > timedelta(hours=1):
        raise HTTPException(
            422,
            "Use an earlier baseline and align times before the two deadlines within one hour.",
        )
    rationale = payload.cohort_rationale.strip()
    if len(rationale) < 10:
        raise HTTPException(422, "Explain why the baseline is comparable.")
    key, created = str(uuid4()), datetime.now(UTC).isoformat()
    result = compare(candidate, baseline, payload.weights.model_dump())
    result.update(
        comparisonId=key,
        createdAt=created,
        stage=payload.stage,
        cohortRationale=rationale,
        candidate={
            "caseId": candidate_run.case_id,
            "runId": candidate_run.id,
            "cutoffAt": candidate_run.information_cutoff_at,
            "inputHash": candidate_run.input_snapshot_hash,
            "issue": issues[0]["displayName"],
            "stageEvidence": payload.candidate_stage.model_dump(
                mode="json", by_alias=True
            ),
        },
        baseline={
            "caseId": baseline_run.case_id,
            "runId": baseline_run.id,
            "cutoffAt": baseline_run.information_cutoff_at,
            "inputHash": baseline_run.input_snapshot_hash,
            "issue": issues[1]["displayName"],
            "stageEvidence": payload.baseline_stage.model_dump(
                mode="json", by_alias=True
            ),
        },
    )
    db.execute(
        text("INSERT INTO pugh_comparisons VALUES (:key,:case,:created,:snapshot)"),
        {
            "key": key,
            "case": candidate_run.case_id,
            "created": created,
            "snapshot": json.dumps(result),
        },
    )
    db.commit()
    return result


@router.get("/pugh-comparisons/{comparison_id}")
def read_comparison(comparison_id: UUID, db: Db):
    snapshot = db.scalar(
        text("SELECT snapshot FROM pugh_comparisons WHERE id=:key"),
        {"key": str(comparison_id)},
    )
    if not snapshot:
        raise HTTPException(404, "Comparison not found.")
    return json.loads(snapshot)


@router.get("/cases/{case_id}/pugh-comparisons")
def case_comparisons(case_id: UUID, db: Db):
    snapshots = db.scalars(
        text(
            "SELECT snapshot FROM pugh_comparisons WHERE candidate_case_id=:key ORDER BY created_at DESC"
        ),
        {"key": str(case_id)},
    )
    return {"items": [json.loads(snapshot) for snapshot in snapshots]}
