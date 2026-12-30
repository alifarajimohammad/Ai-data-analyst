# AI Data Analyst Product Roadmap

Last updated: 2026-10-21

This document is the persistent implementation handoff for the project. It records the current
architecture, product requirements, completed work, remaining work, commands, tests, constraints,
and decisions so a future OpenCode session can continue without relying on previous chat history.

## Session Resume Protocol

Start every new OpenCode session with this instruction:

```text
Read docs/PRODUCT_ROADMAP.md and continue the first incomplete task.
```

For the latest implementation details and immediate next tasks, also read
`docs/SESSION_HANDOFF.md`.

Before writing code in a new session:

1. Read this file completely.
2. Inspect `git status --short`; the repository may contain user changes and untracked work.
3. Do not revert, overwrite, or clean unrelated existing changes.
4. Read the source-of-truth files listed below instead of relying on stale architecture diagrams.
5. Run the smallest relevant test set before and after each change.
6. Update this roadmap immediately after completing or discovering work.
7. Record blockers, failed commands, and verification results before ending the session.

## Product Vision

Build an executive-quality bilingual AI data analyst for telecommunications/network data. Users
ask questions in English or Persian and receive deterministic, traceable answers backed by SQL,
tables, charts, and downloadable reports. The application should be suitable for an office or CEO
presentation while preserving technical depth for analysts.

The long-term product will include:

- Natural-language data analysis in English and Persian.
- Correct bilingual typography and mixed-direction technical content.
- Deterministic KPI interpretation, SQL execution, and unit conversion.
- Executive summaries, charts, evidence tables, and Excel/CSV exports.
- A complete business glossary for tables, columns, KPIs, units, and relationships.
- An MCP server and a dedicated MCP management/inspection tab.
- A separate map-chat experience for geographic analysis.
- Persistent project documentation that survives VS Code/OpenCode session termination.

## Naming

The repository/product name remains **AI Data Analyst**. The React interface currently uses
`PRISM` as a temporary presentation brand. This was not an original project requirement and may
be renamed globally when the final company/product name is provided.

## Current Architecture

### Backend

- Python 3.10.
- FastAPI adapter: `src/api/app.py`.
- Existing Streamlit interface: `src/streamlit_app/app.py`.
- LangGraph construction: `src/graph/builder.py`.
- Main state models: `src/graph/state.py`.
- SQL Server connectivity: `src/db/connection.py` using `pyodbc`.
- Configuration: `src/config/settings.py` and root `.env`.
- Generated artifacts: absolute `output/` directory configured by the API.
- API endpoints:
  - `GET /api/health`
  - `POST /api/analyze`
  - `GET /api/artifacts/{filename}`

### Live LangGraph

The current graph is defined in `src/graph/builder.py` and is the source of truth:

```text
introspect_schema
  -> intent
  -> query
  -> optional chart
  -> answer
  -> optional excel_exporter
  -> END
```

Questions the templates cannot answer are routed by `intent` to `analyst`
(`src/agents/telecom_analyst.py`), which plans read-only SQL over the 45 `telecom` schema tables
using `semantic/telecom_kpi_catalog.yaml`, explains the results, and checks that every number in the
explanation comes from the query rows:

```text
intent -> analyst -> optional excel_exporter -> END
```

The older planner/sql_agent/analyst/visualizer/reporter architecture remains in legacy files and
documentation but is not the currently compiled graph. Do not rewire legacy agents without an
explicit product decision.

### Frontend

- React `18.3.1`.
- Vite `4.5.14`.
- TypeScript `5.7.2`.
- Node.js compatibility: `>=16.14.0`; current machine is Node `16.16.0` and npm `8.11.0`.
- Entry point: `frontend/src/main.tsx`.
- Application shell: `frontend/src/App.tsx`.
- Global styling: `frontend/src/styles.css`.
- Reusable components: `frontend/app/components/`.
- Shared result types: `frontend/app/types.ts`.
- Development proxy: `frontend/vite.config.ts` sends `/api` to `http://127.0.0.1:8000`.
- Query history is currently stored in browser `localStorage` under `prism-history`.

### Important Source-of-Truth Files

- Graph: `src/graph/builder.py`
- State and intent fields: `src/graph/state.py`
- Intent parsing: `src/engine/intent.py`
- KPI definitions and aliases: `src/engine/catalog.py`
- SQL generation: `src/engine/templates.py`
- Deterministic answer formatting: `src/engine/answer.py`
- Deterministic charts: `src/agents/chart_node.py`
- Chart rendering and Persian shaping: `src/tools/chart_builder.py`
- HTTP API: `src/api/app.py`
- React app: `frontend/src/App.tsx`
- React visual system: `frontend/src/styles.css`

### Stale Documentation Warning

`docs/SYSTEM_ARCHITECTURE.md` and portions of `README.md` describe an older PostgreSQL/e-commerce
implementation and an older graph. The live application uses SQL Server and the graph described
above. Update those documents later, but do not use them as implementation truth now.

## Completed Work

### API and Integration

- [x] Added FastAPI around the existing LangGraph pipeline.
- [x] Added startup lifespan initialization for settings, SQL Server, observability, and graph.
- [x] Added API health status and graceful degraded startup reporting.
- [x] Added safe Pydantic/date/decimal serialization.
- [x] Added controlled artifact delivery without exposing local filesystem paths.
- [x] Added CORS support for the local frontend.
- [x] Preserved the existing Streamlit application.
- [x] Added FastAPI and Uvicorn dependencies.

### React Frontend

- [x] Replaced Next.js with React + Vite because the machine cannot install newer Node versions.
- [x] Verified the client on Node `16.16.0`.
- [x] Added responsive desktop/mobile navigation.
- [x] Added executive landing presentation and prompt cards.
- [x] Added markdown reports, charts, SQL evidence, data tables, CSV, and Excel downloads.
- [x] Added local briefing history.
- [x] Added loading and error states.
- [x] Increased UI typography after the initial design was too small for office presentation.
- [x] Replaced the neon palette with an enterprise navy/blue/white/copper theme.
- [x] Fixed sidebar overlap: only history scrolls; settings/profile stay pinned.
- [x] Refined the React interface into a calmer executive workspace with stronger editorial
  hierarchy, professional surfaces, clearer prompt affordances, keyboard focus states, and denser
  mobile layouts.
- [x] Added conversational follow-ups by transmitting the last successful structured intent.
- [x] Added structured clarification cards for deterministic ambiguous-place resolution.
- [x] Added responsive SVG charts with hover values while retaining styled Seaborn PNG downloads.
- [x] Added persistent SQL Server conversation sessions and multi-turn thread rendering with a
  guided deep-dive workflow.
- [x] Added controlled manual SMTP report delivery with generated Excel/PNG attachments and a
  recipient-domain allowlist.
- [x] Added telecom dual-axis charts: payload bars on the left axis and throughput on the right.
- [x] Protected mixed Persian/English technical tokens and parentheses in exported PNG titles.

### Intent and Units

- [x] Added `Intent.output_unit`.
- [x] Added recognition for `GB`, `TB`, `PB`, singular/plural English names, and Persian names.
- [x] Added deterministic decimal conversion from GB to TB/PB at presentation boundaries.
- [x] Kept SQL and raw query rows in GB for auditability.
- [x] Added unit-only follow-up support such as `in PB`.
- [x] Added answer labels, tables, summaries, and checks for requested output units.
- [x] Added chart unit conversion and unit-aware labels.
- [x] Fixed `_num()` parsing regression that caused `showing 0 of 109 rows`.
- [x] Added exact regression coverage for `Daily traffic of Esfahan in PB`.
- [x] Added deterministic semantic metadata questions, beginning with distinct Tehran sector count
  across Huawei and Ericsson tables.

### Semantic Layer Foundation

- [x] Added versioned `semantic/catalog.yaml` for the three current tables, dimensions, grains,
  relationships, known KPIs, units, aggregations, and semantic metrics.
- [x] Added YAML loading and physical table/column validation.
- [x] Added startup validation status to `/api/health`.
- [x] Added read-only `GET /api/semantic/catalog` and `GET /api/semantic/search` endpoints.
- [x] Added exact Persian regression coverage for `میتونی بگی تهران چنتا سکتور داره؟`.

### Charts

- [x] Added Persian font registration and bidi/Arabic shaping in Matplotlib.
- [x] Split mixed-unit KPIs into separate charts instead of placing GB/PB and Mbps on one axis.
- [x] Added localized Persian axis labels while preserving English units.
- [x] Shaped Persian legend values before rendering.
- [x] Return multiple chart artifacts when requested KPIs have incompatible units.

## Current Product Requirements

### Bilingual Behavior

- Persian questions and answers must be RTL and right-aligned.
- English questions and answers must be LTR and left-aligned.
- Mixed technical tokens must remain readable inside Persian text.
- Keep technical units and standard terms in English where appropriate:
  - `GB`, `TB`, `PB`, `Mbps`, `%`, `PRB`, `RRC`, `SQL`, table names, and column names.
- Persian charts should use Persian descriptive words and English numbers/units.
- Example chart axis labels:
  - `مقدار (PB)`
  - `سرعت (Mbps)`
  - `درصد (%)`
- Dates and numerical values should remain unambiguous and should not reverse order in RTL text.

### Executive UI

- All text must remain readable on an office monitor or projector.
- Avoid labels below approximately 11px unless they are nonessential decorative metadata.
- Reports and data tables should use at least 14px where practical.
- Preserve high contrast and restrained enterprise styling.
- Avoid generic chat-app layouts and visual clutter.
- Never allow fixed navigation/profile controls to cover history or content.

### Data Integrity

- Generated numbers must come from query rows, not LLM invention.
- SQL remains read-only.
- Source units remain explicit.
- Unit conversion must be deterministic and testable.
- Mixed-unit values must not share one Y-axis unless a correct multi-axis design is intentionally
  implemented and tested.
- Generated reports should include traceable SQL and source-value metadata.

## Remaining Work

Tasks are ordered by priority. A future session should begin with the first incomplete task.

### Phase 1: Persian Input and Mixed-Direction Output

- [x] Detect the language of the current textarea value in React.
- [x] Dynamically apply `dir="rtl"`/`dir="ltr"` to the question textarea.
- [x] Add CSS for Persian input: `direction: rtl`, `text-align: right`, and
  `unicode-bidi: plaintext`.
- [ ] Confirm caret movement, selection, placeholders, and Enter behavior with Persian input.
- [x] Add reusable rendering for LTR technical tokens inside RTL answers, tables, and metadata.
- [x] Validate Persian markdown tables and SQL blocks through explicit direction/isolation rules;
  browser confirmation remains in the manual matrix.
- [x] Add tests or a documented manual test matrix for mixed Persian/English strings.
- [x] Verify chart title and legend output from a real Persian question through the deterministic
  intent/chart pipeline and generated PNG. A live database-backed API request remains pending.

Acceptance examples:

```text
ترافیک روزانه اصفهان را به PB نمایش بده
سرعت دانلود 4G تهران با نمودار
سهم ترافیک 5G اصفهان در تاریخ 2026-06-08
```

Expected style examples:

```text
ترافیک روزانه استان اصفهان (PB)
سرعت دانلود کاربر 4G (Mbps)
```

### Phase 2: Broader Language Understanding

- [ ] Build a test dataset of real user questions that currently fail or produce poor answers.
- [ ] Expand KPI aliases and telecom terminology in `src/engine/catalog.py`.
- [x] Route questions outside the templates (other KPIs, 2G/3G, voice, cells, cities, busy hour,
  diagnostics) to the catalog-driven telecom analyst instead of "unavailable".
- [ ] Build an evaluation set of real telecom questions for the analyst and track accuracy/latency.
- [ ] Improve intent handling for compound requests, comparisons, and requested output shape.
- [ ] Define behavior for ambiguous questions before relying on the LLM fallback.
- [ ] Add explicit output-format intent where needed: summary/table/chart/map.
- [x] Add previous-intent transmission from the React frontend to the API for real conversational
  follow-ups.
- [ ] Add integration tests using representative English and Persian office-demo questions.

### Phase 3: Database Glossary

- [ ] Define glossary schema for:
  - Tables
  - Columns
  - KPI names
  - English and Persian labels
  - Business definitions
  - Source units
  - Aggregation rules
  - Supported dimensions
  - Date grain and coverage
  - Relationships and joins
  - Examples and caveats
- [x] Decide storage format. Start with version-controlled YAML or JSON unless database-managed
  editing is explicitly required.
- [x] Seed initial glossary entries for:
  - `IRAN_PS_Province_Daily`
  - `TH_H_LTE_Sec_Counter_Hourly`
  - `TH_E_LTE_Sec_Counter_Hourly`
- [x] Add initial glossary backend loader, validation, and read-only API endpoints.
- [ ] Add search/filter/detail UI tab.
- [ ] Add bilingual glossary rendering.
- [x] Validate and profile the 45-table telecom catalog against SQL Server (`D:60609\enrich_catalog.py`).
- [x] Integrate catalog definitions, units, weights, valid ranges, and coverage into analyst prompts.
- [ ] Integrate glossary definitions into intent help.
- [x] Add catalog validation against the live `telecom` schema (`/api/health` `telecom_catalog`).
- [ ] Add approved thresholds and vendor counter formulas to the telecom catalog.

### Phase 4: MCP Server

- [ ] Write an MCP architecture decision before implementation.
- [ ] Identify initial MCP tools and resources. Candidate tools:
  - `list_tables`
  - `describe_table`
  - `search_glossary`
  - `run_readonly_query`
  - `analyze_question`
  - `get_data_coverage`
- [ ] Define strict read-only permissions and row limits.
- [ ] Implement the MCP server separately from the React client.
- [ ] Configure OpenCode MCP integration using the supported OpenCode configuration format.
- [ ] Add audit logs, timeouts, and structured errors.
- [ ] Add an MCP tab in the frontend for status, available tools/resources, request history, and
  diagnostics. Do not expose secrets or unrestricted SQL.
- [ ] Add tests for permission boundaries and malformed tool calls.

Important: MCP configuration is OpenCode configuration work. Load the `customize-opencode` skill
before editing OpenCode MCP configuration files.

### Phase 5: Map Chat

- [ ] Determine available geographic keys and whether province coordinates/GeoJSON already exist.
- [ ] Select a mapping library compatible with Node 16 and current deployment constraints.
- [ ] Define map-chat intents: rank, compare, filter, select province, and explain selected region.
- [ ] Add a backend endpoint/tool returning map-safe geographic data.
- [ ] Add a dedicated map section/tab rather than overloading the analysis screen.
- [ ] Synchronize map selection with a conversational side panel.
- [ ] Support Persian and English province labels.
- [ ] Add legend/unit/date controls and empty-data behavior.
- [ ] Test mobile behavior and large result sets.

### Phase 6: Product Hardening

- [ ] Replace temporary `PRISM` branding with the approved product/company name.
- [ ] Add authentication and authorization before non-local deployment.
- [ ] Restrict CORS through environment settings for deployment.
- [ ] Add request rate limits and concurrency controls.
- [ ] Add persistent server-side sessions/history if multi-user use is required.
- [ ] Add deployment configuration and environment documentation.
- [ ] Update stale architecture and README sections.
- [ ] Add end-to-end browser tests.
- [ ] Run accessibility checks, especially RTL keyboard behavior and contrast.
- [ ] Add an executive demo script and stable demo questions.

## Known Issues and Risks

- Persian textarea direction is not yet dynamic.
- Conversation context is held in the current browser session and restored when a history entry is
  opened; it is not yet persisted as a complete multi-turn server-side conversation.
- Existing browser history may contain artifact URLs from older runs. Regenerate analyses after
  chart/backend changes.
- Generated chart filenames use timestamps with second-level resolution plus group suffixes. Avoid
  introducing collisions in concurrent production use.
- API analysis uses `asyncio.to_thread`, but the graph and database work are synchronous. Add
  concurrency controls before high-volume deployment.
- FastAPI initializes the database and graph at startup; failed database initialization leaves the
  API in degraded mode until restart.
- CORS origins are currently local development origins.
- Local history is browser-specific and not shared across users or machines.
- The current repository worktree contains many modified/untracked files. Future sessions must not
  clean or revert them without explicit user approval.
- Root `.env` contains real environment configuration and must never be committed or displayed.
- README still includes stale PostgreSQL/e-commerce sections after the current React quick start.
- Temporary files/archives such as root `=` and `src/agents.rar` exist. Do not delete them unless
  explicitly approved.

## Commands

Run commands from `D:\AIAgent\ai-data-analyst` unless noted.

### Backend Development Server

```powershell
python -m uvicorn src.api.app:app --reload --port 8000
```

Poetry alternative:

```powershell
poetry run uvicorn src.api.app:app --reload --port 8000
```

Health check:

```text
http://127.0.0.1:8000/api/health
```

### React Development Server

```powershell
cd D:\AIAgent\ai-data-analyst\frontend
npm run dev
```

Open:

```text
http://localhost:3000
```

### Frontend Production Build

```powershell
cd D:\AIAgent\ai-data-analyst\frontend
npm run build
```

For complete first-time setup, startup, health-check, test, and troubleshooting instructions, see
`docs/RUN_APPLICATION.md`.

### Tests

Focused API tests:

```powershell
python -m pytest tests\unit\test_api.py -v
```

Unit and intent/chart tests relevant to recent work:

```powershell
python -m pytest tests\unit\test_intent.py tests\unit\test_answer_units.py tests\unit\test_chart_node.py -v
```

All unit tests:

```powershell
python -m pytest tests\unit -v
```

Python syntax checks:

```powershell
python -m py_compile src\api\app.py src\engine\intent.py src\engine\answer.py src\agents\chart_node.py src\tools\chart_builder.py
```

### Existing Streamlit Interface

```powershell
poetry run streamlit run src/streamlit_app/app.py
```

## Current Verification Status

Last verified on 2026-10-19:

- [x] FastAPI module imports successfully.
- [x] API serialization/artifact tests: 2 passed.
- [x] PB/TB answer and mixed-unit chart focused tests: 6 passed.
- [x] Intent, answer-unit, and chart focused suite previously passed: 18 passed.
- [x] Exact 109-row `Daily traffic of Esfahan in PB` regression passed.
- [x] Python compile checks passed for recently changed backend files.
- [x] React TypeScript + Vite production build passed on Node `16.16.0`.
- [x] React TypeScript + Vite production build passed after dynamic Persian textarea direction.
- [x] React TypeScript + Vite production build passed after mixed-direction result rendering.
- [x] React TypeScript + Vite production build passed after the executive UI refinement.
- [x] Conversation, clarification, API, routing, and chart focused suite: 36 passed.
- [x] React TypeScript + Vite production build passed with interactive SVG charts.
- [x] Semantic catalog, exact Persian sector-count, SQL template, answer, API, and query suite:
  52 passed.
- [x] Persian chart test using a real question and generated PNG: 4 chart-node tests passed.
- [x] Runtime frontend dependency audit previously reported 0 production vulnerabilities.
- [x] Full unit test suite rerun on 2026-10-21: 227 passed.
- [x] Live DB + LLM analyst runs recorded in `docs/SESSION_HANDOFF.md` (2026-10-21).
- [ ] Live database end-to-end API request has not been recorded in this document.
- [ ] Live Persian chart API request was blocked because `http://127.0.0.1:8000` was not running.
- [ ] Browser visual regression testing is manual only.
- Persian input/caret behavior still requires the documented browser checks in
  `docs/PERSIAN_UI_TEST_MATRIX.md`; no browser automation framework is currently installed.

## Demo Questions

Use these after starting both servers:

```text
Daily traffic of Esfahan in PB
Top 5 provinces by total traffic on 2026-06-08
Average PRB utilization of Huawei vs Ericsson
4G and 5G share of Esfahan daily with chart
ترافیک روزانه استان اصفهان را به PB نمایش بده
سرعت دانلود 4G تهران با نمودار
```

For chart changes, always submit a new analysis. Browser history may point to images generated by
an older backend implementation.

## Decision Log

### 2026-10-17: React/Vite instead of Next.js

The machine runs Node `16.16.0` and the user cannot install software with administrator access.
Next.js 15 required a newer Node runtime. The frontend was therefore converted to React 18 and
Vite 4, which build successfully in the current environment.

### 2026-10-17: Unit conversion at presentation boundary

Traffic source columns are GB. SQL and query rows remain GB for auditability. Requested TB/PB
conversion occurs deterministically in answers and charts. Decimal conversion is used:

```text
1 TB = 1,000 GB
1 PB = 1,000,000 GB
```

### 2026-10-17: Split mixed-unit charts

Traffic and throughput cannot share one Y-axis because their scales and units are incompatible.
The chart node groups requested KPIs by display unit and returns one chart artifact per group.

### 2026-10-17: Persistent roadmap

This file is the handoff mechanism for future OpenCode sessions. It must be updated whenever
requirements, architecture, task status, tests, commands, or known blockers change.

### 2026-10-21: Catalog-driven telecom analyst

The `telecom` schema has 45 tables and ~1,200 KPIs; hand-written templates cannot cover it. The
analyst uses an LLM only to plan SQL and to write the explanation. Safety and correctness stay in
code: read-only validation, catalog-table allowlist, row limit and timeout, catalog-provided units,
aggregation and weight columns, valid ranges, and a numeric grounding check. The rule templates keep
the questions they already answer correctly and instantly.

## End-of-Session Checklist

Before ending any future session:

1. Update completed and remaining checkboxes in this file.
2. Record exact tests/builds run and their result.
3. Add newly discovered bugs and risks.
4. Record any architecture decision that affects future work.
5. Confirm startup commands are still correct.
6. Leave the first incomplete task clear and actionable.
