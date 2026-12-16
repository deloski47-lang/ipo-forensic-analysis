# IPO Forensic Analysis Engine

A local-first, evidence-driven research tool for analysing **Indian Mainboard IPOs** and preparing auditable, company-specific listing-day research reports.

## Non-negotiable constraints

- **₹0 total budget:** no paid APIs, data, AI, hosting, software, upgrades or paid fallback services.
- **Mainboard IPOs only:** SME IPOs are out of scope.
- **Local-first with a complete manual fallback:** offline research, calculations and reporting work from saved/user-supplied evidence. For an identified IPO, the app must also attempt acquisition through approved source connectors and show per-source outcomes; no provider is assumed until free/permitted access and coverage are verified.
- **Evidence over fluency:** AI never invents values, sources, pages, timestamps or citations.
- **Deterministic finance:** material calculations are reproducible, documented and tested.
- **No unvalidated prediction claims:** scenarios are conditional calculations unless a model is validated on appropriate out-of-sample data.

## Start here

Read the canonical documents in this order:

1. [Project Brief](docs/IPO_Forensic_Analysis_Project_Brief_v1.0.md)
2. [Product Requirements Document](docs/IPO_Forensic_Analysis_PRD_v1.0_APPROVED.md)
3. [Indicator Catalogue & Data Dictionary](docs/IPO_Indicator_Catalogue_and_Data_Dictionary_v1.0.md)
4. [Data Source & Feasibility Audit](docs/IPO_Data_Source_and_Feasibility_Audit_v1.0.md)
5. [Application Flow](docs/app-flow.md)
6. [UI/UX Design Specification](docs/design.md)
7. [Technical Design](docs/TECHNICAL_DESIGN.md)
8. [Database Schema — proposed v0.2](docs/database-schema.md)
9. [Implementation Blueprint & Data Contract](docs/implementation-blueprint.md)
10. [Implementation Plan](docs/implementation-plan.md)
11. [Agent rules](AGENTS.md)

The repository Markdown files are the source of truth. Update the existing file when a decision changes; use Git history rather than creating numbered copies or routine download files. Existing historical filenames are preserved for now, and every link must use their actual paths.

## Current status

The project requirements, evidence-source baseline, application flow, UI/UX design, technical architecture, proposed SQLite schema, and implementation plan are recorded in the canonical Markdown documents. The [Implementation Blueprint & Data Contract](docs/implementation-blueprint.md) now fixes the P0 frontend/backend stack, target file tree, API paths, JSON fields, nullability, enums, error envelope, configuration variables, local storage layout and build gates. These are specifications, not evidence that the application has been implemented or tested. Before feature development, validate the local scaffold, align docs/database-schema.md and migration 0001 with the blueprint, approve the initial P0 formula register and define representative fixtures. Implementation must work without paid services, a single external provider or AI. Source-acquisition orchestration and interconnection of available fundamentals, valuation, QIB/NII/retail subscription and GMP signals remain required; connectors need dated feasibility evidence before enablement.


## Local development

The working application changes are being built on a review branch from the scaffold. Review the active pull request before merging.

### Prerequisites

- Python 3.12 (recommended and used by CI). Python 3.14+ is not supported by the current dependency set.
- Node.js 22.22 or newer (the chosen React Router v8 release requires Node.js 22.22+; the current Vite release also has a minimum Node.js version).
- Git.

### Start the app with one command (Windows PowerShell)

From the repository root, run `.\\scripts\\start-dev.ps1`. For manual setup, use the backend and frontend commands below.

### Start the backend (Windows PowerShell)

    cd backend
    py -3.12 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip
    pip install -e ".[dev]"
    uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

The API applies checked-in Alembic migrations at startup, stores research cases and evidence in the per-user SQLite database, supports evidence-backed manual Mainboard identity confirmation, local PDF upload with SHA-256 integrity hashes, human evidence review, manual evidence-linked facts and listing-signal observations with indicator-catalogue IDs and explicit human review, Decimal-based gross listing-scenario calculations, analysis-readiness diagnostics, partial immutable analysis runs for saved scenario gross returns, and immutable report snapshots with offline HTML/DOCX exports. It exposes case create/list/reopen/rename/archive endpoints. No automated source connectors or financial formula registry is enabled yet.

### Start the frontend (a second terminal)

    cd frontend
    npm install
    npm run dev

Open http://127.0.0.1:5173. The screen should show whether the local API is reachable. From the frontend folder, run npm run typecheck, npm run lint and npm test. From the backend folder, run pytest.

### Important current limitation

The current build supports local research cases, evidence registration and review, evidence-backed manual Mainboard identity confirmation, manual facts and listing-signal observations, gross-return scenarios, partial immutable analysis runs, immutable HTML/DOCX reports, and local backup/restore. Automated source connectors and the complete financial formula/cross-signal engine are not yet implemented.

## V2 listing signal import (FR-040)

Start the backend and open http://127.0.0.1:8000/docs under **listing signal import**.
Download the template via GET /api/v1/observations/template.csv. Use one case evidence item per CSV.
Example with fictional data:

```csv
signal,value,observed_at,published_at,retrieved_at,publisher
GMP,-5,2025-01-01T14:00:00+05:30,,2025-01-01T14:05:00+05:30,Example
```

GMP is unofficial INR per share. QIB, NII and RETAIL use nonnegative multiples without an x suffix.
Only published_at can be blank. Supply timestamps with offsets. Use POST /api/v1/cases/{case_id}/observations/import with case_id, evidence_id and the file (UTF-8, 500 rows, 1 MiB maximum).
The entire upload rolls back on errors or duplicates against the same evidence. Review the imported candidates in the case.
The CSV hash and line are retained, so keep the original file. This offline path supports repeated snapshots while live provider approval remains pending. No live retrieval or return forecast is included.

## V2 Step 1.2 — Xflot research preview

In PowerShell on the v2/listing-data branch, set the environment variable in the same shell before startup:

```powershell
$env:IPOFA_XFLOT_PREVIEW = "1"
.\scripts\start-dev.ps1
```

Set it to "0" and restart to disable Xflot. See Step 1.2B for the additional feeds. Back up existing data before first startup (migration 0010).
Creating a case checks the [Xflot](https://www.xflot.com) mainboard directory. Only unique normalized names match.
Review the evidence, confirm the issue in the existing workflow and refresh the case after about 70 seconds.
The server tries the detail endpoint after confirmation and schedules one in-process retry on cooldown while running.
No automatic identity confirmation. Directory cache lasts one hour and detail cache five minutes. Requests share a 65-second minimum interval per database, including forced refreshes.
Use http://127.0.0.1:8000/docs under source acquisition for POST /api/v1/cases/{case_id}/acquisition/run with {} or GET .../acquisition/latest and .../acquisition/attempts.
History records one attempt per requested supported category per real request. Cache hits do not count as requests.
Source conflicts remain evidence only. Clean confirmed matches can add candidate unofficial GMP or category multiples. Raw provider dates remain metadata because their time precision is unverified.
Never infer zero demand from absent rows. No automated financials, valuation, news or price predictions. No new frontend controls.

## V2 Step 1.2B — additional providers

Xflot and the additional sources are enabled by default. The app queries IPOS Markets and GMP Today after you confirm a mainboard issue. Existing confirmed cases can use `POST /api/v1/cases/{case_id}/acquisition/run` in the API docs with an empty JSON object.
To run offline, set both `IPOFA_XFLOT_PREVIEW` and `IPOFA_ADDITIONAL_SOURCES` to `0` before launch.

Review the imported observations and separate provider results under acquisition/latest and analysis/readiness. The feeds can overlap upstream and may refer to different times or definitions. Provider values stay separate, and no value is automatically accepted. GMP Today is a limited unofficial sample. IPOS Markets can supply publisher-reported category multiples with an unpublished denominator, which is marked as unchecked. Its overall subscription and lower bounds never stand in for a category multiple. Existing frontend evidence and observations views show saved records. Use the API docs for detailed source states.

## V2 Step 1.3 — listing signal quality

Open the local API docs and use GET /api/v1/cases/{case_id}/observations/quality.
Pass informationCutoffAt with an ISO timestamp and UTC offset for the application-deadline
or listing-morning view. Omitting it uses the current time. The API checks timestamps,
review status, units, and same-time disagreements. A true zero is retained. Only records
already saved by the cutoff are considered. Connector subscription multiples require a
checked category denominator. Use INR/share and INR for manual GMP observations and
multiple for subscription. Provider timestamps kept only as metadata remain unverified.
Initial freshness limits are 24 hours for GMP and 48 hours for category subscription,
relative to the requested cutoff. These are conservative defaults and are not backtested.
Analysis snapshots retain the quality decisions alongside the raw evidence.

## V2 Step 2 — listing-day indicators

Use GET /api/v1/cases/{case_id}/observations/listing-indicators in the local API docs. Supply informationCutoffAt with a UTC offset for a historical view, or omit it for the current view. New scenario analysis runs persist the indicator output and reports render it from the saved snapshot.

The engine uses eligible Step 1.3 inputs for GMP (GMP-01) and QIB/NII/retail (DEM-01/02/03), with GMP range and change (GMP-03), category movements (DEM-05), and GMP as a percentage of the confirmed upper issue price band (GMP-06). Movements require distinct timestamps from one comparable series. A series uses the same evidence and metric definition, or matching publisher and comparisonBasis metadata for separate evidence items. Use comparisonBasis only when the methodology and subscription denominator match. Category relative change is undefined from zero. Hourly rates require intervals of at least one minute. Three comparable timestamps allow change in hourly rate. No input values are averaged across providers.

A missing indication remains blank, including where source quote times or category denominators are unchecked. Market and sector trends, peer listing data, valuation, live float and price forecasts require separate inputs or later work.

## V2 Step 3 — cross-signal checks

The listing-indicators endpoint and new analysis reports compare GMP direction against QIB,
NII and retail subscription direction. They also compare QIB against NII and retail.
A comparison requires at least half the longer observation window to overlap, with each
corresponding endpoint within one hour. These provisional thresholds have not been backtested.
Findings preserve input evidence and report aligned, divergent, neutral or unavailable.
They describe observed movement and do not contribute an automatic adjustment to GMP.
