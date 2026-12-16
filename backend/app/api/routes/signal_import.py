"""Offline listing-signal intake. Each file belongs to one case evidence item."""
import csv
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.routes.observations import get_case, now_iso, serialize
from app.db import get_db
from app.models import EvidenceItem, MarketObservation
from app.schemas.observations import ObservationListResponse

router = APIRouter()
HEADER = "signal,value,observed_at,published_at,retrieved_at,publisher"
SIGNALS = {
    "GMP": ("GMP-01", "gmp"),
    "QIB": ("DEM-01", "subscription_qib"),
    "NII": ("DEM-02", "subscription_nii"),
    "RETAIL": ("DEM-03", "subscription_retail"),
}


@router.get("/observations/template.csv", response_class=PlainTextResponse)
def template():
    return PlainTextResponse(HEADER + "\n", media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=signals.csv"})


def instant(raw):
    try:
        value = datetime.fromisoformat(raw)
        if "T" not in raw or value.tzinfo is None:
            raise ValueError
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except (ValueError, OverflowError):
        raise ValueError("Use ISO timestamps with timezone, e.g. 2026-01-01T14:00:00+05:30.") from None


def candidate(row, case_id, evidence_id, digest, line, now):
    if len(row) != 6:
        raise ValueError("Expected six columns.")
    signal, raw, observed, published, retrieved, publisher = (v.strip() for v in row)
    signal = signal.upper()
    if signal not in SIGNALS or not 1 <= len(publisher) <= 200:
        raise ValueError("Provide GMP, QIB, NII or RETAIL and a publisher.")
    gmp = signal == "GMP"
    if not re.fullmatch(r"-?[0-9]{1,12}(?:\.[0-9]{1,8})?", raw) or (not gmp and Decimal(raw) < 0):
        raise ValueError("Use a plain decimal. Only GMP can be negative.")
    observed, retrieved = instant(observed), instant(retrieved)
    published = instant(published) if published else None
    times = [datetime.fromisoformat(t) for t in (observed, published, retrieved, now) if t]
    if times != sorted(times):
        raise ValueError("Check observation, publication and retrieval order or future dates.")
    code, category = SIGNALS[signal]
    key = json.dumps([signal, str(Decimal(raw).normalize() or 0), observed, published, publisher.casefold()])
    return MarketObservation(
        id=str(uuid5(UUID(evidence_id), key)), case_id=case_id, evidence_id=evidence_id,
        indicator_code=code, signal_category=category, segment=None if gmp else signal,
        raw_value_text=raw, value_numeric=raw, currency="INR" if gmp else None,
        unit="INR/share" if gmp else "multiple",
        metric_definition="Unofficial GMP per share" if gmp else f"{signal} subscription as reported",
        observed_at=observed, published_at=published, retrieved_at=retrieved, recorded_at=now,
        entry_method="imported", review_status="candidate",
        definition_metadata_json=json.dumps({"publisher": publisher, "csvSha256": digest, "line": line}),
    )


@router.post("/cases/{case_id}/observations/import", response_model=ObservationListResponse, status_code=201)
def import_csv(case_id: str, evidence_id: UUID, file: UploadFile, db: Session = Depends(get_db)):
    """One cited source per CSV. Use INR per share for GMP and multiples for QIB/NII/RETAIL.
    Include timezone offsets. Only published_at may be empty. Review candidates after import.
    """
    case = get_case(db, case_id)
    evidence = db.get(EvidenceItem, str(evidence_id))
    if not evidence or evidence.case_id != case.id:
        raise HTTPException(422, "Select evidence from this case.")
    data = file.file.read(1_048_577)
    if len(data) > 1_048_576:
        raise HTTPException(413, "Maximum CSV size is 1 MiB.")
    digest = hashlib.sha256(data).hexdigest()
    now = now_iso()
    items = {}
    reader = None
    try:
        reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader, []) != HEADER.split(","):
            raise ValueError("Expected header " + HEADER)
        for row in reader:
            if not row:
                continue
            if len(items) >= 500:
                raise ValueError("Maximum 500 observations per file.")
            item = candidate(row, case.id, evidence.id, digest, reader.line_num, now)
            if item.id in items:
                raise ValueError("Duplicate observation within this file.")
            items[item.id] = item
        if not items:
            raise ValueError("No observations supplied.")
    except (ValueError, csv.Error) as exc:
        raise HTTPException(422, f"CSV line {reader.line_num if reader else 1}: {exc}") from exc
    db.add_all(items.values())
    case.last_activity_at = case.updated_at = now
    case.case_changed_since_last_run = True
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Duplicate or conflicting records. No rows imported.") from exc
    return ObservationListResponse(items=[serialize(item) for item in items.values()], total=len(items))
