# IPO Forensic Analysis Engine

A local-first, evidence-driven research tool for analysing **Indian Mainboard IPOs** and preparing auditable, company-specific listing-day research reports.

## Non-negotiable constraints

- **₹0 total budget:** no paid APIs, data, AI, hosting, software, upgrades or paid fallback services.
- **Mainboard IPOs only:** SME IPOs are out of scope.
- **Local-first with a complete manual fallback:** offline research, calculations and reporting work from saved/user-supplied evidence. For an identified IPO, the app must also attempt acquisition through approved source connectors and show per-source outcomes; no provider is assumed until free/permitted access and coverage are verified.
- **Evidence over fluency:** AI never invents values, sources, pages, timestamps or citations.
- **Deterministic finance:** material calculations are reproducible, documented and tested.
- **No unvalidated prediction claims:** scenarios are conditional calculations unless a model is validated on appropriate out-of-sample data.


## V2 roadmap — Indian mainboard IPOs, listing-day exits

**Objective.** Explain the evidence for an application and a first-day exit. Start with timestamped GMP as a benchmark. Test whether demand, market conditions and issue characteristics improve on it. Keep the probability of allotment separate from the return if allotted. Preserve the project’s ₹0, local-first and manual/offline requirements. Live providers must have documented access terms, attribution, data definitions and failure behavior.

### Decision cutoffs and outputs

- **Application view.** Use a cutoff before the applicable broker submission and bid/mandate deadline. Record the exact timestamp and timezone. Never use later subscription revisions, listing-morning quotes, the final offer price if still unknown, or actual listing outcomes in this view.
- **Listing-morning view.** Use a separate cutoff before the intended exit decision. Refresh eligible quotes and market context. Use final subscription only as a dated, explicitly closed-book reference when available. It cannot pass as fresh bidding momentum.
- **Outcome evaluation.** Record the exchange opening price separately from a practical, predeclared sell reference such as first-five-minute VWAP where available. Record price source, slippage or cost assumptions and unresolved gaps. Keep these outcomes out of predecision inputs.
- Preserve source links, measurement and publication times, recorded/reviewed times, units, verification state and immutable report inputs. Missing data stays missing, disputed records remain visible, and a genuine zero stays zero. A single historical case tests workflow behavior. It does not validate predictive accuracy.

### Build order and exit gates

| Step | Scope and completion gate | Status |
| --- | --- | --- |
| 1.1 Offline intake | Import evidence-linked CSV observations for GMP, QIB, NII and retail. Validate units and timestamps, prevent duplicate imports and preserve review state. | Implemented |
| 1.2 and 1.2B Acquisition | Resolve the mainboard issue, retrieve available source data, preserve per-provider results and support manual entry. Keep permission, coverage and attribution checks. Avoid treating providers that share upstream data as independent confirmation. | Implemented with partial source coverage |
| 1.3 Data quality | Enforce decision cutoffs, units, freshness, review and denominator checks. Keep gap reasons and provenance with the analysis. Preserve snapshots as records are added. | Core checks implemented. Live timestamp and denominator coverage remain limited. |
| 2 Listing-day indicators | Calculate GMP level, trajectory, range and percentage using the price reference known at the cutoff. Keep category demand and trajectory separate. Add verified peer pricing, offer/float and market context as usable data becomes available. | GMP and demand core implemented. Context signals remain open. |
| 3 Cross-signal analysis | Compare aligned trends and show agreement, divergence, flat or unavailable with links to the evidence. Extend the reviewed rule set to valuation, offer structure/tradable supply and material market/company events when usable. Prove both decision views on one real IPO. | Directional core implemented. Groww archived replay passes. Broader context rules remain open. |
| 4 Pugh matrix | Choose a recorded comparison baseline from comparable observations at the same decision stage. Use better/similar/worse/unavailable with traceable inputs, configurable weights if justified, coverage and sensitivity. Make missing criteria visible and avoid double-counting. | API implemented. Empirical weights and historical validation remain open. |
| 5 Historical validation | Collect dated mainboard IPO samples, legally sourced opening and executable exit references, and data-availability timestamps. Compare against a timestamp-matched GMP-only baseline using chronological tests, report errors, downside misses, sample counts and coverage. Check leakage and thin cohorts. | Backtest API implemented. Broad matched real-IPO coverage is still pending. |
| 6 Optional ML | Start with simple regularized baselines for listing return or deviation from GMP. Compare held-out performance for low-GMP surprises and overhyped offerings. Publish uncertainty and abstain when coverage is poor. Ship a model only if it improves on the baseline out of sample. | Pending |
| 7 Allotment and expected return | Estimate allotment only from appropriate category rules and valid-application/allocation evidence. Show conditional return, downside and fees separately. Combine into expected per-application value only when inputs are defensible. | Pending |
| 8 Dashboard and release | Surface application and listing-morning views, coverage, source links, comparison context, and reports. Check real cases, offline fallback, backups and deterministic calculations before release. | Pending |

The [repository implementation plan](docs/implementation-plan.md) and [approved requirements](docs/IPO_Forensic_Analysis_PRD_v1.0_APPROVED.md) retain the wider forensic requirements. The V2 order above prioritizes the listing-day workflow without marking the wider requirements complete.

### Pre-Step-4 acceptance report — Groww IPO

Reproduce from the backend directory with `python -m pytest -q tests/test_groww_archived_replay.py`. The test runs on an isolated SQLite database. It uses archived observations and a simulated capture/review clock, and exercises the normal evidence, identity, CSV, review, indicators, analysis and report APIs. Archived live-blog post times stand in for underlying market observation times where the archive does not expose a separate measurement time. This is a point-in-time replay with real reported values. No live production capture or historical model performance is claimed.

| Decision view (IST) | Source observations | Verified report behavior |
| --- | --- | --- |
| 7 Nov 2025, 16:35, before the 17:00 published UPI deadline | GMP ₹5.50 at 14:37:22 → ₹5.00 at 16:30. At 15:00:29 → 15:58:07, QIB 16.32× → 22.02×, NII 12.00× → 14.15×, retail 8.55× → 9.19×. | GMP diverged from all three demand trends. QIB agreed directionally with NII and retail. The morning record is excluded and the report links the bidding evidence. |
| 12 Nov 2025, 09:00, before listing | GMP ₹5.00 at 07:02, published at 08:04:07. | Report uses the morning quote and omits stale demand from current signals. All cross-checks are unavailable because fresh subscription momentum does not exist after the bidding window. |

Sources: [NSE issue information](https://www.nseindia.in/market-data/issue-information?series=EQ&symbol=GROWW&type=Past), [offer opening advertisement](https://indiaipo.jpmorgan.com/content/dam/jpmorgan/documents/india-private-limited/billionbrains-garage-groww-opens-today-ad.pdf), [ET bidding-day archive](https://m.economictimes.com/markets/stocks/live-blog/groww-ipo-gmp-billionbrains-garage-ventures-subscription-status-price-band-share-price-listing-date-expert-review/amp_liveblog/125122024.cms), and [ET listing-morning archive](https://economictimes.indiatimes.com/markets/stocks/live-blog/groww-share-price-live-updates-groww-ipo-listing-price-gmp-date-and-time-latest-market-news-24-oct-2025/liveblog/125263293.cms).

### Inputs eligible for the first Pugh baseline

- **GMP level and movement.** Keep source-attributed, time-aligned quotes and normalize the latest GMP by the issue-price reference known at the decision time. Use one combined GMP criterion or keep movement as explanation to avoid counting correlated input twice. The replay verifies publication of the reported quotes, which remain unofficial.
- **Institutional demand.** Admit QIB level or movement as a criterion only when the category basis and denominator are documented and the decision stage matches. Groww's intraday press-reported multiples are enough to exercise workflow behavior. Their snapshot denominators remain unverified and those multiples do not set the weighted baseline.
- **NII and retail.** Use comparable category data for breadth and crowding context. Avoid making them independent positive votes for the same demand move without validation.
- **Divergence and freshness.** Treat an aligned-window conflict as an explanation or caution. Use freshness, provenance and coverage as gates. No extra bonus for a finding already derived from scored signals.
- **Comparable cohort.** Choose mainboard IPOs using a predeclared size/sector and market regime where available, and matching decision stage. No baseline learned from Groww alone, no mixing the two cutoffs, and no substitution of missing inputs with zero. Keep unverified valuation, float, event and market inputs unavailable until admissible.

**Acceptance result.** The archived workflow passed and the report exposed the expected missing data. Automatic production coverage and predictive validation remain open. This replay preceded Step 4 and does not establish a comparison baseline.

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

## V2 Step 4 — evidence-gated Pugh matrix

In the local API docs, use **POST /api/v1/pugh-comparisons** with `candidateRunId`,
an earlier `baselineRunId`, `stage` (`application` or `listing_morning`),
`candidateStage` and `baselineStage` (each has `decisionDeadlineAt` with an offset and
the saved run’s linked, reviewed `evidenceId`), and `cohortRationale`. Choose a different
mainboard issuer in a comparable sector/size/regime. The app records that rationale and
checks both cutoff dates and times relative to their cited deadlines. It does not
infer the applicable broker deadline or select a peer automatically. The two lead
times must be within an hour. Use the listing-time decision deadline for listing morning.

The weighted criteria are GMP-implied premium (similarity band ±1 percentage point)
and QIB subscription (±0.5× with matching definitions). The weights default to 1 each
and optional `weights` takes integer `gmp` and `qib` values from 1–10. Unscored NII,
retail, and agreement/divergence context stays visible. The bands and ±25% sensitivity
range are design defaults and have not been backtested. Higher readings improve the
rating against the chosen peer; they do not imply a profitable exit.

Use a reviewed evidence link for each input. For manual QIB data, enter
`definitionMetadata.denominatorShares` as a positive integer and a matching
`definitionMetadata.comparisonBasis` that describes the category/anchor convention.
For connector data the provider must have checked the denominator and supplied its
venue. Older snapshots without this metadata stay ineligible for the QIB criterion.
Missing or incomparable inputs appear as unavailable. The aggregate and sensitivity
remain empty unless both criteria qualify. The archived Groww demand rows still lack
verified denominators and cannot establish a complete score.

Saved comparisons retain both input hashes and the evidence used. Retrieve one via
**GET /api/v1/pugh-comparisons/{comparison_id}** or list candidate comparisons via
**GET /api/v1/cases/{case_id}/pugh-comparisons**. Migration 0011 runs on startup.

## V2 Step 5 — chronological listing-day backtest

The backend can save cited listing outcomes and run a reproducible evaluation in the local API docs. Migration 0012 runs on startup.

1. Save an analysis run at the desired application or listing-morning cutoff, with a reviewed, linked deadline reference. Save the matching same-stage Pugh comparison where there is enough evidence. Choose and document the peer/cohort rules before looking at returns.
2. Use **POST /api/v1/cases/{case_id}/listing-outcomes**. Cite reviewed evidence for the issue price, NSE or BSE opening time, published outcome date and time, and exit price. Choose `opening` or `first_5m_vwap`. For VWAP, supply the sourced VWAP covering the first five minutes from the documented open. Keep opening and VWAP as distinct outcome records. No observed VWAP is inferred from opening price. Both are benchmarks; trade fills and allotments can differ.
3. Use **POST /api/v1/listing-backtests** with one stage and one exchange/exit reference. Set `holdoutStartDate`, the cohort description, the Pugh weights used by all included comparisons, and any `exitSlippageBps` (applied to exit price) and `costsOnEntryBps` (applied to entry notional). Each sample supplies an `analysisRunId`, a `decision` object with `decisionDeadlineAt` and `evidenceId`, and optional `outcomeId` and `pughComparisonId`. Missing records remain visible. The supplied cohort is limited to one run per issuer.
4. Pick `recorded_live` for runs and Pugh comparisons saved by their decision deadlines. Calibration labels must also have been both published and recorded before the first holdout decision. Use `archived_replay` for reconstructed cases. That mode gates labels on documented publication time and flags potential hindsight in cohort selection. Plan the split and protocol before inspecting outcomes; this API cannot verify that a researcher chose the protocol blind.
5. Retrieve the immutable result and its hash with **GET /api/v1/listing-backtests/{backtest_id}**, or list saved runs using **GET /api/v1/listing-backtests**.

### Evaluation protocol

- Use the price reference available in each saved snapshot for the GMP forecast. Compute realized gross/net returns from the separately sourced actual issue price and the declared exit benchmark. Model entry-notional costs and exit slippage consistently across forecasts and outcomes; the defaults are zero.
- The date split is by listing date. A calibration label is excluded if it became available on or after the earliest holdout **decision**, even if the calibration IPO listed before the holdout listing date. The calibration statistics then stay frozen for all holdout rows.
- Compare raw GMP, GMP plus the overall average net-return error on the paired calibration set, and GMP plus the average error for the matching Pugh score direction. Require at least three earlier comparable outcomes per direction by default. A missing comparison or thin direction leaves the Pugh forecast unavailable rather than assigning zero. Compare all three forecasts on the exact same holdout rows and separately report GMP-only coverage.
- Report mean absolute error, signed forecast bias, missed loss counts and coverage. Paired surprise diagnostics use GMP ≤5% and net results at least 5 percentage points above the GMP forecast for low-GMP upside, or GMP ≥15% and net results at least 5 percentage points below it for high-GMP disappointment. These are provisional reporting thresholds, with event/flag counts and precision/recall. The metrics are descriptive, especially for thin samples.

### Verified sample and remaining validation

The archived Groww test checks both stages against the same sourced NSE opening print. The ₹100 issue price and ₹112 NSE open imply +12% before costs, versus +5% from the saved GMP at each cutoff. That is a 7 percentage-point absolute error with zero cost assumptions. Both stage runs correctly return GMP-only because they lack a complete scored Pugh comparison. The NSE price and issue price are reported by [Reuters](https://www.reuters.com/world/india/growws-parent-lists-12-premium-after-754-million-india-ipo-2025-11-12/). No source-backed first-five-minute VWAP was entered for Groww.

The paired path, thin-group fallback and embargo on late labels are covered by automated tests with explicitly synthetic outcomes. Groww validates the plumbing with real archived data, not the Pugh signal's predictive value. Collect a larger source-backed cohort across market conditions before interpreting performance or starting optional ML development.
