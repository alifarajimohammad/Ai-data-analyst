# Session Handoff

Last updated: 2026-10-21

Use this instruction in the next OpenCode session:

```text
Read docs/PRODUCT_ROADMAP.md and docs/SESSION_HANDOFF.md, then continue the first incomplete task.
```

## Current State

The application is a bilingual English/Persian telecom data analyst with:

- FastAPI and LangGraph backend.
- React and Vite frontend.
- SQL Server data access.
- Deterministic intent parsing, SQL templates, answers, and chart generation.
- Interactive SVG charts and downloadable PNG/Excel artifacts.
- Multi-turn browser conversations and optional SQL Server conversation persistence.
- Structured clarification for ambiguous locations.
- Manual SMTP report delivery.
- Initial version-controlled YAML semantic layer.
- Catalog-driven telecom analyst over the 45 `telecom` schema tables (added 2026-10-21).
- ReAct analyst with self-critique replaced the rule-based intent path (2026-10-22, owner's decision).
- MCP server exposing the same catalog/SQL tools (`python -m src.mcp_server`).

The live graph (`src/graph/builder.py`) is:

```text
agent <-> tools            LLM calls search_kpis / find_places / describe_table / list_tables /
                           data_coverage / run_sql (TelecomToolkit, in-process, parallel)
agent -> critic            on final_answer / no_data / ask_clarification
critic -> agent            when the self-check finds problems (ANALYST_MAX_CRITIQUES rounds)
critic -> finalize -> optional excel_exporter -> END
```

Do not bring back the keyword intent/template path or the older planner/analyst/reporter graph
without an explicit decision. Their modules (`intent_node`, `query_node`, `answer_node`,
`chart_node`, `telecom_analyst`'s node, `engine/*`) are still on disk and tested but not wired.

## Session 2026-10-22 (later): MTN Irancell vs MCI data, charts, cleanup

Main document now: `docs/SYSTEM_GUIDE.md` (graph, nodes, KPI definitions, actions log, recommendations).
- `D:\MTN.xlsx` loaded by `scripts/load_operator_data.py` into `telecom.mtn_province_daily` and
  `telecom.operator_compare_daily`; semantic catalog `semantic/operator_catalog.yaml` (merged by
  `load_telecom_catalog`). The existing database is MCI (verified against the workbook).
- Charts: MTN yellow / MCI blue (`src/tools/chart_style.py` + `interactive-chart.tsx`), grouped bars,
  relevance rules in the prompt, critic keep/drop.
- Unused code, old docs and diagrams moved to `_archive/` (git mv where tracked). Schematic:
  `docs/graph_schematic.png` (`scripts/draw_graph_schematic.py`).

## Session 2026-10-22: ReAct analyst, self-critique, MCP server

Owner asked to drop rule-based NLP: the LLM chooses KPI, technology, vendor and grain itself, and
says in Persian/English when no data exists. Also reported: "PPM / payload per bandwidth" was never
answered (no `ppm` alias; the keyword selector routed "payload" to the province rules, so the sector
`sector_bandwidth_mhz_*` columns never reached the planner).

- `src/tools/telecom_toolkit.py`: `TelecomToolkit` (catalog search with derived-KPI glossary incl.
  PPM = SUM(GB)/SUM(MHz), place spellings per table, table description, coverage, guarded
  `run_sql`). Leading `;` is stripped; DECLARE/variables get a fix-it hint.
- `src/agents/react_analyst.py`: agent / tools / critic / finalize nodes. Critic = rules (rows exist,
  every number in the answer is in a result incl. date parts, NULL-first rankings, no_data only after
  a search) then a fast LLM review (right KPI/tech/vendor/place/date/aggregation, answerable
  next_steps). Tool node runs calls in parallel, drops duplicates, max 6 calls per turn. Finalize
  reuses `_report`, `_analyst_insight`, `render_chart` from `telecom_analyst.py`, so the API/UI
  payload is unchanged. no_data reply: "Sorry, based on what I have learned about this database,
  we can't find any data ..." / "متأسفانه بر اساس شناختی که از این پایگاه داده دارم ...".
- `src/mcp_server/`: MCP SDK 2.x `MCPServer` with the same six tools (stdio or `--http PORT`).
  The graph calls the toolkit in-process: MCP is for other clients, it adds IPC, not speed.
- `create_llm(..., reasoning=)` sends OpenRouter `reasoning`; `ANALYST_REASONING=off` by default.
- State: `messages`, `evidence`, `final`, `agent_steps`, `critique_rounds` on `AnalystState`.
- Backups of replaced files: `.backup/20261022/`.

Measured with `xiaomi/mimo-v2.6-flash` (OpenRouter), real SQL Server:

| Question | Before | After |
|---|---|---|
| Tehran 4G PPM, latest day | not answered | 23 s, per-vendor + total, 15 excluded sectors |
| Isfahan 4G PPM, busy hour (fa) | not answered | 41 s |
| Worst Tehran 4G DL throughput sectors + why | 30-60 s | 64 s (422 s with reasoning on) |
| VSWR alarms Nokia 5G Yazd | "not available" | 11 s, no-data + closest KPIs |
| Total 4G payload per vendor Tehran (API) | rules ~0.1 s (province only) | 44 s |

Almost all time is LLM turns (SQL 0.0-0.8 s). Hidden reasoning made turns 30-85 s; turning it off
cut them to 2-30 s. Simple questions are slower than the old rule path; a faster model is the lever.

## Session 2026-10-21: Telecom Analyst

### Problem

The app only answered questions the rule templates matched (province PS traffic/throughput in
`dbo.IRAN_PS_Province_Daily`, Tehran LTE sector counters). It never saw the 45 tables loaded into the
`telecom` schema (introspection reads `dbo` and `.env` limits `DB_INCLUDE_TABLES` to three tables),
replied "not available" for CSSR, drop, handover, availability, voice, VoLTE, CQI, and uplink, and
never interpreted results.

### Catalog corrections (`D:\20260609`)

- `generate_catalog.py`: token-based KPI rules. Fixed CDR classified as mobility/higher-is-better,
  `TBF_*` given unit TB, availability-with-blocking classified as congestion, `UEs` tokenization,
  CSSR/IHSR/OHSR/RxQual/RAB-establish/CQI>20 classification. `other` family 341 -> 3, unknown units
  323 -> 99. Backups: `generate_catalog.py.bak_20261020`, `telecom_kpi_catalog.yaml.bak_20261020`.
- New `enrich_catalog.py` (re-runnable, no Excel reads) validates and profiles against SQL Server:
  - 34 physical column names corrected from `telecom.column_mapping` (digit-prefixed columns are
    stored as `kpi_4g_...` in SQL Server).
  - `unnamed` (Persian region) and `contractor` moved from metrics to dimensions.
  - 69 all-null KPIs flagged `all_null` (they were nvarchar because the source column was empty).
  - Profile per metric (non-null rows, min, max, mean); 85 KPIs have counter-glitch rows outside
    0..100 (e.g. 200% success, 1023% availability) and carry `valid_range`.
  - `weight_column` per non-additive KPI (DL KPIs by DL GB, UL by UL GB, voice tables by Erlang).
  - Coverage per table: dates, rows, vendor/province values, city null share, entity counts.
  - `geography_values`: 31 provinces with Persian names, cities, spellings, and the two-letter
    province codes used by busy-hour sector tables. Site naming rule verified: cell/site/sector names
    start with the province code (99.9-100% agreement), so 3G CC3 tables without a province column
    filter with `LEFT([elementid1],2)='ES'`.
  - Writes `catalog_validation_report.md` (0 errors, 0 warnings at last run).

### Application changes

- `semantic/telecom_kpi_catalog.yaml`: copy of the validated catalog.
- `src/semantic/telecom.py`: catalog index, question signals (KPI family, technology, vendor, grain,
  voice, busy hour, diagnostic, Persian/English provinces and cities), table/metric selection,
  compact prompt context, `check_tables()` SQL guard, live-schema validation.
- `src/agents/telecom_analyst.py`: plan (LLM, JSON) -> read-only SQL guarded by
  `validate_readonly_sql` + `check_tables` -> execute with row limit and timeout -> re-plan once with
  the error -> facts (rows, stats, category counts) -> narrative (LLM) -> number grounding check with
  one retry; unverified numbers are listed under the answer and in checks. Evidence tables, method,
  assumptions, and SQL are appended deterministically. Planner may return a structured clarification.
- `src/agents/intent_node.py`: `analyst_reasons()` routes to the analyst when the rules fall back
  (`llm`, `unavailable`, `no_data`), for non-legacy KPI families, voice, busy hour, cell/city/BSC/RNC
  grain, 2G/3G, Nokia, cities, diagnostic wording, nationwide sector counts, and follow-ups of an
  analyst turn. Demo questions such as `Daily traffic of Esfahan in PB` stay on the templates.
- `Intent.analyst_context` carries the previous analyst turn for follow-ups.
- `src/config/settings.py`: `AnalystSettings` (`ANALYST_*`), `DatabasePool.execute_query(timeout=)`.
- `/api/health` adds `telecom_catalog` (summary, validity, missing columns).

### Verification (2026-10-21)

- `python -m pytest tests\unit -q`: 227 passed (185 existing + 42 new in
  `test_telecom_catalog.py` and `test_telecom_analyst.py`).
- `python enrich_catalog.py`: 0 errors; `python validate_catalog_database.py`: all tables resolved.
- Live DB + LLM (`xiaomi/mimo-v2.6-flash`):
  - `Which 4G sectors in Tehran have the worst download throughput, and why?` -> 2 queries over the
    three vendor sector tables, congestion / near-idle / availability groups, vendor benchmark, chart,
    Excel; 125 s.
  - `چرا سرعت دانلود 4G در کرج پایین است؟` -> Persian answer, Karaj vs network, all numbers grounded; 43 s.
  - `In 3G, which cells in Esfahan have the highest voice call drop rate?` -> with the site-code
    prefix rule: Esfahan Huawei CC3 cells (ES2U...) ranked, numbers grounded; 66 s.
  - `Compare VoLTE traffic of Ericsson, Huawei and Nokia` -> Erlang totals and shares per vendor; 175 s.
  - `Daily traffic of Esfahan in PB` -> unchanged template answer, 0.1 s.

### Follow-up fixes (2026-10-21, after user testing)

- Bug: `تعداد cell های اصفهان 4G` answered 1 cell. In the 4G `*_cell_info_*` tables `[enodeb]` holds
  the cell name and `[index]` holds the province code; the planner counted `[index]`.
  `enrich_catalog.py` now detects ID-column roles from values (`province_code`, `cell`), records a
  verified `entity_key` per table, and builds `geography_values.provinces[].inventory`
  (cells/sectors per technology and vendor), which also gives the vendor footprint
  (e.g. Esfahan is Huawei-only).
- Operator naming rule (from the user, verified 99.8-100% in the data) is in
  `catalog.naming_convention`: `TH1L0001A1` -> province TH, layer code 1L, site TH0001,
  sector TH0001A, carrier 1; LTE band map 1L/7L=L2600, 2L/8L=L1800, 3L/6L/9L=L2100, 5L=L2300,
  AL/4L=L900; carrier = band + 'F' + 10th character. 3G uses U, 5G N (two carrier digits), 2G G.
- Cell/sector/site counts (optionally per band or carrier, technology, vendor, province) are answered
  in code by `TelecomCatalog.inventory_plan()` without the LLM, in under a second. Site counts are not
  added across technologies.
- Planner context now includes the naming convention and the vendor footprint of mentioned provinces.
- Verified live: Esfahan cells 41,724 (all Huawei); Tehran 4G cells 71,286 (Ericsson 51,806,
  Huawei 19,030, Nokia 450); band and carrier breakdowns sum to totals. Unit tests: 238 passed.

### Executive UI and 3G (2026-10-21, later)

- 3G recognition: `TECH_TERMS` now includes report families (RD2/CC2 = 2G, RD3/CC3 = 3G, RD4 = 4G),
  layer names (U900/U2100, L1800...) and Persian forms (سه جی، تری جی...). CC2/CC3 imply voice.
  3G cell names use U layer codes (1U, 2U, 7U, 8U); their band names are NOT confirmed, so
  per-band/carrier answers show the raw code (2UF1). When the network team confirms, fill
  `NAMING_CONVENTION["umts_band_by_layer_code"]` in `D:\20260609\enrich_catalog.py`, re-run it, copy.
- "Which vendors serve X?" answered from inventory; planner rules state provinces are multi-vendor
  and per-vendor counts add up (verified: no cell appears under two vendors).
- Structured answers: every analyst/inventory result carries `insight` (headline, tiles, findings,
  interpretation, next_steps, chart, tables, sql, verified/unverified). `GET /api/network/overview`
  returns catalog inventory (no DB call).
- React: `network-overview.tsx` (start page stat tiles, vendor mix by technology, largest
  provinces, click to ask), `insight-view.tsx` (badges: direct vs AI, numbers verified, time;
  tiles; vendor-mix chart; findings; interpretation; clickable follow-ups; evidence tabs; Excel;
  method/SQL), `vendor-mix.tsx` (stacked bars, fixed vendor colours Ericsson #2a78d6,
  Huawei #eb6834, Nokia #1baf7a), live loading timer, `?q=` shareable question links,
  styles in `src/insight.css`.
- Verified: 253 unit tests; `npm run build`; headless-Edge screenshots of the start page and a
  Persian band-breakdown answer; live API analyst answer for Esfahan worst sectors in 46.5 s,
  all numbers grounded.

### Province history, rankings, entity charts (2026-10-21, later)

- `dbo.IRAN_PS_Province_Daily` (109 days, 31 provinces, payload 2G-5G + 4G/5G throughput) stays the
  source for province traffic/history questions (rule templates). The analyst now also gets it in its
  context (`TelecomCatalog.history_lines`) for province trend/"why did traffic change" questions,
  and `check_tables` allows exactly this one dbo table. Verified live: "Why did Esfahan 4G traffic
  change over the last week?" queried it (54 s, grounded).
- Deterministic rankings (`TelecomCatalog.ranking_plan`): busiest/least-loaded sites, sectors, or cells
  by 4G UL+DL GB over all vendors in the place, site = LEFT(sector, 6); zero-traffic entities are
  counted, not ranked; returns share of the place's traffic. "پرترافیک", "busiest", "least loaded"
  recognised. Site/sector questions route to the telecom schema (hourly sector questions stay on rules).
- Relative days: "پریروز"/"day before yesterday" added to `src/engine/dates.py`; for telecom tables the
  latest loaded day counts as "yesterday" and a missing day is stated explicitly in the answer.
- Charts and rankings are labelled by the network object (sector/site/cell), not by vendor:
  planner rule, backend `_entity_column`, React `InteractiveChart` label column, new
  `ranking-bars.tsx`.
- Verified: 263 unit tests, `npm run build`, screenshots of Persian and English rankings.

### Province comparison and on-topic follow-ups (2026-10-21, evening)

Reported bug: `میتونی برام ترافیک روزانه تهران رو با یزد مقایسه کنی با نمودار` drew one merged line for
both provinces, and the "next questions" panel was unrelated to the question.

- Root causes: React `InteractiveChart` drew all rows (`Date, NE, value`) as a single series (SQL was
  correct); `DeepDive` was a static list of three English prompts shown under every answer.
- `interactive-chart.tsx`: long-format rows are pivoted to one line per province/sector/vendor.
- `chart_node.py`: PNG charts use one line per entity when there are several (no dual-axis or KPI melt
  across provinces); Persian chart titles use Persian province names.
- `Intent.compare` (2+ provinces); compare words (`مقایسه`, `vs`, `نسبت به`, `چند برابر`...) turn on the
  chart. `answer.py` writes a comparison headline (daily average, peak, total, ratio, days led) and a
  `Date | Tehran | Yazd` table, with Persian names in Persian answers.
- `نسبت به` / `چند برابر` / `relative to` no longer select the technology-share KPIs unless share/سهم/درصد
  is said explicitly.
- "lowest/highest ... on the latest day" is now a ranking on the latest day (before, `latest` won and
  the ranking was lost).
- `src/engine/followups.py`: up to 3 next questions on the same places, KPI, and technology, each
  answerable by the templates; returned as `follow_ups` in `/api/analyze` and shown by `DeepDive`
  (only for non-insight answers; analyst answers keep `insight.next_steps`). Narrator prompt now asks for
  follow-up questions on the same place/technology/KPI.
- Router: province-level template questions that mention 2G/3G stay on the templates.
- Verified: 275 unit tests (new `tests/unit/test_compare_followups.py`), `npm run build`, live API
  (1.4 s, Tehran ≈ 8.6x Yazd, higher on all 108 days), headless-Edge screenshot with two lines.

### "Lowest" rankings (2026-10-21, evening)

- Bug: every ascending ranking (`کمترین ...`, `least loaded sectors`) failed in SQL Server because the
  template wrote `HAVING <alias> IS NOT NULL` (aliases are not allowed in HAVING); the LLM retry then
  returned raw column names, so the answer table was empty. Templates now repeat the aggregate in HAVING.
- `query_node.align_kpi_columns` renames raw KPI columns from LLM SQL to the catalog alias.
- `کم ترافیک` / `least loaded` / `lowest traffic` are min terms (sector rankings sort ASC).
- Rank answers say lowest/highest, use Persian province names in Persian, and follow-ups focus on the
  first-ranked province (trend, traffic vs throughput, opposite ranking).
- Verified live: `کدام استان‌ها کمترین سرعت دانلود 4G را در آخرین روز داشتند؟` -> Fars 7.83 Mbps,
  Kohgiluyeh 9.18, Alborz 9.37 on 2026-08-16, 1.7 s; 278 unit tests.

### Follow-up scope (2026-10-21, evening)

- Bug (user report): after `Tehran vs Yazd`, `کدام استان‌ها کمترین سرعت دانلود 4G ...` ranked only Tehran and
  Yazd. Any question without a place inherited the previous places, even "which provinces", "rank
  provinces", "top 5 provinces", "whole country".
- `intent.py` follow-up rules now: all-province / national / top-N / `RANK_ALL_TERMS` questions never
  inherit places; "now 5G" keeps the previous measure (throughput stays throughput); "compare it with
  Yazd" keeps the previous place; the previous period is kept unless the question states one; a ranking
  or extreme follow-up keeps its direction (lowest/highest) and top N.
- `tests/unit/test_follow_up_scope.py` (14 multi-turn cases); 292 unit tests. Verified live with the
  UI's `previous_intent`: turn 2 ranks 31 provinces, turn 3 `حالا 5G` -> 5G throughput lowest on 2026-08-16.
- Lesson: single-question tests missed this; the evaluation set (Next Tasks 1) must include
  multi-turn chains.

### Persian rendering of analyst answers (2026-10-21, night)

- User report: Persian answers mixed raw column names (`dl_user_throughput_mbps`, `ps_volume_gb`) and
  were visually scrambled (numbers/parentheses on the wrong side of cell names).
- `src/semantic/kpi_names.py`: `kpi_label()` turns snake_case result columns into readable names
  (fa: head noun first, e.g. سرعت دانلود کاربر (Mbps); en: DL user throughput (Mbps)); `humanize_text()`
  replaces column names left in the narrative and drops backticks. The narrator receives `KPI_NAMES`
  and a rule to use them; humanizing runs after the number-grounding check. Every insight table gets
  `column_labels` (set in `_serialize_result`).
- Frontend: `rich-text.tsx` renders Persian prose RTL and isolates each Latin/number token
  (IDs, numbers with %/unit) so the bidi algorithm cannot reorder them; used in insight view and
  template markdown. Removed `unicode-bidi: plaintext` from markdown/finding/headline CSS (it ignored
  the explicit `dir`). Analyst charts draw only the planned KPI (`ChartArtifact.series`), legends use
  readable labels, single-KPI category charts are bars.
- Bugs found on the way: (1) analyst ascending rankings returned cells with NULL KPI first;
  `null_ranking_problems()` sends such plans back for re-planning and the planner prompt requires
  `IS NOT NULL`. (2) Notes after the answer table were parsed as table rows (missing blank line).
- 299 unit tests (`test_kpi_names.py` new); `npm run build`; headless-Edge screenshots checked.
- Known: LLM analyst answers for the same question can pick different throughput columns/filters
  between runs (e.g. Golestan 3G worst cells differed). Deterministic 3G/2G rankings
  (extend `ranking_plan`) would make these stable.

### RNC/BSC, voice rankings, data coverage, Persian places (2026-10-21, late)

- Data: the telecom schema now holds 3 loaded days (2026-06-08, 2026-10-05, 2026-10-19); 5G tables and
  `kpi_4g_city_daily_report` stop at 2026-06-08. Coverage records `loaded_days`; `resolve_day` notes
  a requested day that is not loaded (before, any day inside the range was accepted).
- Semantic layer (`D:\20260609\enrich_catalog.py`, backup `.bak_20261021`): new `controllers[]`
  (100 RNC, 155 BSC): code, type, technology, vendor, stored_values, cells, provinces, tables. Rule from
  the owner: RNC = R + number + vendor letter in [elementid]; BSC = B... in [bsc]. Huawei 3G stores
  `City_Rnnn H` (`Ahwaz_R612H`), so filters use stored_values. Rule text in `naming_convention.rules`.
- `TelecomCatalog`: `controllers`, `Signals.controllers` (sets technology/vendor/grain),
  `unknown_controllers()` + `similar_controllers()` (deterministic "does not exist, closest codes"),
  `controller_lines()` in planner context, `is_coverage_question()` / `coverage_summary()`.
- Deterministic voice ranking `_voice_ranking_plan`: 2G/3G daily cell tables with a CS Erlang column
  (cs_traffic / cs_erlang / tch_traffic), by RNC/BSC or province; site/sector from the cell name.
  A city question ranks the city's province with an explicit note (voice tables have no city column).
  `_ranking_answer` is unit-generic (GB or Erlang).
- Terms: ارلانگ (voice + traffic), Erlang as a traffic term, typo سات -> site.
- Coverage answer ("آخرین دیتای موجود ... چه تاریخی"): latest date over all tables, loaded days, lagging
  tables, dbo ranges; no LLM.
- Persian places (catalog matcher): آ/ا unified in `normalize`, 2-letter Persian names (قم), rule-engine
  short forms (سیستان، کهگیلویه، چهارمحال) unless they are city names, longest-first masking
  (خرم‌آباد no longer also matches the city "آباد"), shared city names resolved by a province named in the
  question, else the provincial capital.
- Verified live: R171E Erlang site ranking 0.8 s; Shiraz voice ranking with note; R117E unknown;
  coverage 0.02 s; Qom ranking. 324 unit tests (`test_controllers_places.py` new).

### Split Persian names (2026-10-21, late)

- `cell های کم ترافیک اذر بایجان غربی`: "اذر بایجان" (split word) matched no province, so the rules
  fell back to Tehran sector tables and the analyst ranked the whole network. `term_pattern` now
  allows an optional space between letters of Persian names longer than 3 letters (longest name still
  wins: کرمان vs کرمان شاه). Verified live: West Azarbaijan low-traffic 4G cells, 0.65 s.
  Bottom rankings say «کم‌ترافیک» instead of «برتر». 330 unit tests.

### Open items (as of 2026-10-21)

1. 3G band mapping: waiting for the owner to supply which `1U`/`2U`/... layer code means which UMTS
   band (U900/U2100). Fill `umts_band_by_layer_code` in `NAMING_CONVENTION` in
   `D:\20260609\enrich_catalog.py`, run `python enrich_catalog.py --copy-to
   D:\AIAgent\ai-data-analyst\semantic`, restart the API. Do not guess the mapping.
2. Rankings cover 4G data traffic (GB) only; 2G/3G/5G traffic and voice (Erlang) rankings still go
   through the slower LLM path. Extend `ranking_plan` with the same pattern if needed.
3. Speed: ReAct answers take 11-65 s (every question now uses the LLM). A faster `ANALYST_MODEL`
   (and `ANALYST_CRITIC_MODEL`) in `.env` is the owner's choice.
4. `telecom` schema holds only one day (2026-06-08); multi-day history exists only at province level
   in `dbo.IRAN_PS_Province_Daily`.

Constraints that still apply: never display or commit the root `.env`; SQL stays read-only; never
invent telecom thresholds; do not delete root `=` or `src/agents.rar` without explicit approval.

## Earlier Session Work

### Persian and Mixed Direction

- Added dynamic RTL/LTR question-input direction.
- Added mixed-direction isolation for reports, tables, metadata, and SQL.
- Added `docs/PERSIAN_UI_TEST_MATRIX.md`.
- Improved Persian PNG title shaping for technical tokens such as `5G`, `PB`, `Mbps`, English
  names, and parentheses.

### Frontend

- Refined the interface into a professional navy/copper executive workspace.
- Added responsive interactive SVG charts with hover values.
- Kept server-generated Seaborn/Matplotlib PNG files as downloadable chart artifacts.
- Added multi-turn conversation thread rendering.
- Added a guided deep-dive panel for issue discovery, conditions, and root-cause follow-ups.

### Conversations

- React sends the previous successful structured intent to `/api/analyze`.
- Follow-ups can inherit KPI, place, unit, vendor, sector, and related context.
- Added structured clarification models and UI option cards.
- Added SQL Server persistence using application-owned tables:

```text
dbo.app_analysis_sessions
dbo.app_analysis_messages
```

- Added endpoints:

```text
GET /api/conversations
GET /api/conversations/{session_id}
```

Conversation persistence degrades gracefully if the SQL account cannot create or write these tables.

### Charts

- Payload/traffic and throughput now use one telecom-style dual-axis chart when exactly one of each
  is requested:
  - Payload is a bar chart on the left axis.
  - Throughput is a line on the right axis.
- Other incompatible units remain separated.

### Email

- Added manual outbound report delivery through SMTP.
- The UI can send the report summary with generated Excel and PNG attachments.
- Recipient domains can be restricted with an allowlist.
- Attachments are resolved only from the configured output directory; arbitrary paths are rejected.
- Email setup is documented in `docs/RUN_APPLICATION.md`.
- Automatic inbox reading and automatic replies are not implemented yet.

### Semantic Layer

- Added `semantic/catalog.yaml`.
- Added `src/semantic/catalog.py` for loading and validating the YAML catalog.
- Current catalog includes:
  - Three known source tables.
  - Table grain and dimensions.
  - Existing traffic and throughput definitions.
  - Sector payload and weighted throughput.
  - Known semantic relationships and caveats.
  - Distinct sector count metric.
- Added startup validation against live SQL Server table and column names.
- Added endpoints:

```text
GET /api/semantic/catalog
GET /api/semantic/search?q=<text>
```

- `/api/health` now includes semantic catalog validation status.

### Exact Bug Fixed

This Persian question now uses deterministic intent, SQL, and answer generation:

```text
میتونی بگی تهران چنتا سکتور داره؟
```

It counts distinct sector identities across both vendor tables without double-counting:

```sql
SELECT COUNT(DISTINCT SECTOR) AS Sector_Count
FROM (
    SELECT SECTOR FROM TH_H_LTE_Sec_Counter_Hourly
    UNION
    SELECT SECTOR FROM TH_E_LTE_Sec_Counter_Hourly
) AS sectors
```

## Important Files

```text
semantic/catalog.yaml
src/semantic/catalog.py
src/engine/catalog.py
src/engine/intent.py
src/engine/templates.py
src/engine/answer.py
src/agents/chart_node.py
src/tools/chart_builder.py
src/services/conversation_store.py
src/services/email_sender.py
src/api/app.py
frontend/src/App.tsx
frontend/src/styles.css
frontend/app/components/result-view.tsx
frontend/app/components/interactive-chart.tsx
frontend/app/components/deep-dive.tsx
frontend/app/components/email-report.tsx
```

## Verification

Most recent semantic regression command:

```powershell
python -m pytest tests\unit\test_api.py tests\unit\test_intent.py tests\unit\test_templates.py tests\unit\test_answer_units.py tests\unit\test_semantic_catalog.py tests\unit\test_query_node.py -v
```

Result:

```text
52 passed
```

Recent email/chart/conversation-focused suite:

```text
39 passed
```

Frontend verification:

```powershell
cd D:\AIAgent\ai-data-analyst\frontend
npm run build
```

Result: TypeScript and Vite production build passed.

Python compile checks also passed for recently modified backend files.

## Running the Application

Complete instructions are in:

```text
docs/RUN_APPLICATION.md
```

Short version, first terminal:

```powershell
cd D:\AIAgent\ai-data-analyst
python -m uvicorn src.api.app:app --reload --port 8000
```

Second terminal:

```powershell
cd D:\AIAgent\ai-data-analyst\frontend
npm run dev
```

Open:

```text
http://localhost:3000
```

## Environment Notes

- Root `.env` contains real configuration. Never display or commit it.
- PyYAML was added to `requirements.txt` and `pyproject.toml`.
- SMTP environment variables are documented in `docs/RUN_APPLICATION.md`.
- The SQL Server account needs create/write permissions for persistent conversation tables.
- If it lacks those permissions, analytics still runs without persistent history.
- Node.js is currently `16.16.0`; keep frontend dependencies compatible with Node 16.
- The worktree contains many existing modified and untracked files. Do not clean or revert them.

## Next Tasks

Continue with the telecom analyst first.

1. Build an evaluation set of 30-50 real English and Persian telecom questions (worst cells, drops,
   CSSR, handover, VoLTE share, availability, vendor comparison, follow-ups) and record pass/fail for
   table choice, filters, aggregation, grounding, and latency. Run it after every prompt/catalog change.
2. Get approved KPI thresholds and vendor counter formulas from the network team and add them to the
   catalog (`thresholds`, `formula`); then the analyst can say "breaches target" instead of ranking only.
3. Choose a faster/stronger `ANALYST_MODEL` (current flash model: 45-125 s per question).
4. Render analyst answers in the React UI with their own layout (multiple evidence tables, method
   section collapsed); today they arrive as one markdown report plus the primary table.
5. Review `D:\20260609\catalog_validation_report.md` "Metrics needing review" (91 units unconfirmed,
   12 RxQual direction) with the network team.

Earlier semantic-layer tasks (still open):

1. Expand metadata-question support:

```text
چند استان داریم؟
چند سکتور هواوی داریم؟
چند سکتور اریکسون داریم؟
تعداد سکتورها در آخرین روز چقدر بوده؟
چه KPIهایی برای سکتورها داریم؟
داده سکتورها از چه تاریخی موجود است؟
```

2. Expand `semantic/catalog.yaml` when the user provides the complete KPI catalog:

- Business definitions
- English and Persian aliases
- Physical columns and formulas
- Source and output units
- Time/geographic/vendor aggregation rules
- Weighted numerator and denominator rules
- Valid ranges
- Null and zero behavior
- Thresholds and targets
- Supported dimensions
- Preferred charts
- Ownership and approval status

3. Add a semantic glossary UI using `/api/semantic/catalog` and `/api/semantic/search`.

4. Replace hardcoded frontend KPI aliases with API-provided semantic presentation metadata.

5. Extend structured clarification to missing thresholds, dates, technologies, vendors, and output
   shape. Never invent telecom thresholds.

6. Add deterministic guided investigations after threshold definitions are available, beginning
   with low-throughput cells and payload/throughput correlation.

7. Add metadata-only MCP tools after the semantic catalog stabilizes:

```text
list_tables
describe_table
search_catalog
list_kpis
describe_kpi
get_relationships
get_data_coverage
```

Load the `customize-opencode` skill before editing OpenCode MCP configuration.

## Known Limitations

- `semantic/catalog.yaml` (three dbo tables) is an initial draft; the telecom catalog
  (`semantic/telecom_kpi_catalog.yaml`) is validated against SQL Server but KPI definitions are
  inferred from headers.
- Complete KPI definitions, vendor formulas, and approved thresholds have not yet been provided.
- The telecom schema currently holds one measured day (2026-06-08); trend questions need more loads.
- Analyst answers depend on the LLM plan; SQL is guarded (read-only, catalog tables only, row limit,
  timeout) and numbers are grounding-checked, but table/filter choice can still be wrong.
- Browser behavior checks in `docs/PERSIAN_UI_TEST_MATRIX.md` remain manual.
- Live database end-to-end results are not recorded in the roadmap.
- Conversation persistence has not been exercised against a live SQL account in this session.
- SMTP delivery has safety unit tests but has not been tested against a real mail server.
- Automatic email inbox polling and replies are intentionally not implemented.
- Server-side user authentication is not implemented; the current default user is `local-user`.
