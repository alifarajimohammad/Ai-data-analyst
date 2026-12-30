# Telecom AI Analyst — System Guide

Last updated: 2026-10-22. This is the main document of the project. Start here.

| What | Where |
|---|---|
| This guide | `D:\AIAgent\ai-data-analyst\docs\SYSTEM_GUIDE.md` |
| Graph schematic (PNG) | `D:\AIAgent\ai-data-analyst\docs\graph_schematic.png` |
| How to start / stop the app | `docs\RUN_APPLICATION.md` |
| Session history and open items | `docs\SESSION_HANDOFF.md` |
| Operator data loader (MTN.xlsx) | `scripts\load_operator_data.py` |
| Schematic generator | `scripts\draw_graph_schematic.py` |

---

## 1. What the application does

A bilingual (Persian / English) analyst for mobile-network KPIs. A question goes to a LangGraph
**ReAct agent**: the LLM searches a semantic KPI catalog, resolves place names, writes read-only SQL
against SQL Server, reads the rows, and answers like a RAN performance engineer. A **self-critique**
step checks the answer before it is shown. The React UI shows the answer, KPI tiles, evidence tables,
an interactive chart (when one helps) and Excel/PNG downloads.

Two operators are in the database:

| Operator | Tables | Grain |
|---|---|---|
| **MCI** (Hamrah-e Aval, همراه اول) | 45 `telecom.*` vendor tables (Ericsson / Huawei / Nokia, 2G–5G, cell / sector / BSC / RNC / city, daily and busy hour) | cell…province, few days |
| **MCI** | `dbo.IRAN_PS_Province_Daily` | province × day, months |
| **MTN Irancell** (ایرانسل) | `telecom.mtn_province_daily` | province × day, 2024-07-23 → |
| **MTN Irancell vs MCI** | `telecom.operator_compare_daily` | province × day + national row, 2024-07-23 → |

A question that names no operator is answered for MCI (and the answer says "MCI").

---

## 2. The graph

![graph](graph_schematic.png)

Built in `src/graph/builder.py` (`build_graph`). Node functions are in `src/agents/react_analyst.py`
(`create_react_nodes`). Edges are verified against the compiled graph each time the schematic is drawn.

| Node | What it does | Reads | Writes (state) |
|---|---|---|---|
| **agent** | One LLM turn with the tools bound. First turn gets the question, language instruction, the previous turn's context and a **catalog search already run in code on the question** (saves one LLM turn). The turn is **streamed and cut** as soon as the model repeats a tool call or passes 4 calls (`invoke_capped`): some models otherwise emit the same call 100+ times until max_tokens. On the last allowed turn only the finishing tools are offered. | `messages`, `agent_steps`, `critique_rounds` | `messages`, `agent_steps`, `final` (plain-text finish) |
| **tools** | Executes the turn's tool calls in parallel (4 threads). Skips duplicates (same call in this or an earlier turn) and calls beyond 4 per turn (`MAX_CALLS_PER_TURN`). `run_sql` results become evidence `q1, q2, …`. A finishing tool (`final_answer`, `no_data`, `ask_clarification`) is recorded in `final`. | last AI message | `messages` (tool replies), `evidence`, `final` |
| **critic** | Self-critique. **Rules** (code): the answer must be backed by rows; every number must appear in a result (dates, rounding and % of 0–1 shares allowed) or be a simple difference / sum / ratio / % change of two values in the same row or the same column (`_ungrounded`); ascending rankings must not start with NULLs; `no_data` only after a catalog search. **LLM review** (fast model): right KPI / technology / vendor / place / period / grain, correct aggregation (no summed rates, weighted averages only over non-NULL rows, averages within min–max), operator tables used for operator questions, answerable follow-ups, and **chart keep / drop**. The LLM review runs **once**; problems → one revision round, after which only the code rules re-check (no second LLM call). Code rule `chart_not_wanted()`: a best/worst question (…ترین, lowest, highest, top…) without a chart/trend request never gets a chart. | `final`, `evidence`, `messages` | `messages` (feedback), `final`, `critique_rounds`, `checks` |
| **finalize** | No LLM. Builds the report markdown, insight (headline, findings, interpretation, next steps, tiles, evidence tables, SQL), the chart and the intent context for follow-ups. `no_data` → bilingual "we can't find any data" message plus the closest data that exists. | `final`, `evidence` | `report`, `insight`, `charts`, `query_result`, `intent`, `checks` |
| **excel_exporter** | Excel workbook with the answer, data and charts. Only when the primary query has rows. | state | `excel_path` |

Routing (`react_analyst.py`): `route_after_agent` (tool calls → tools, else → critic),
`route_after_tools` (finish recorded → critic, else → agent), `route_after_critic` (`final` cleared by a
revision → agent, else → finalize), `route_after_finalize` (rows → excel, else → END).

### How to change the graph

| You want to… | Change |
|---|---|
| Add a node | write `def my_node(state, config=None) -> dict` in `react_analyst.py` (or a new module), `graph.add_node(...)` and edges in `build_graph`, add the edge to `LABELS` in `scripts/draw_graph_schematic.py`, run it |
| Change agent behaviour / rules | `REACT_SYSTEM` prompt in `react_analyst.py` (sections OPERATORS, TOOLS, SPEED, SQL RULES, FINISHING, CHARTS) |
| Change what the critic checks | `rule_issues()` (code checks), `chart_not_wanted()` (chart rule) and `CRITIC_SYSTEM` (LLM review) in `react_analyst.py` |
| Change speed guards | `MAX_CALLS_PER_TURN`, `invoke_capped()`, the prefetch in `_task()` (`react_analyst.py`); `ANALYST_MAX_STEPS` |
| Add a tool | method on `TelecomToolkit` (`src/tools/telecom_toolkit.py`) + args model + entry in `build_tools()` and `dispatch()` in `react_analyst.py`; expose it in `src/mcp_server/server.py` too |
| Add a derived KPI (ratio of columns) | `DERIVED_KPIS` in `telecom_toolkit.py` (aliases, needed families, definition) |
| Change answer layout | `finalize` / `_narrative` in `react_analyst.py`; report helpers `_report`, `_analyst_insight` in `telecom_analyst.py` |
| Switch models / speed | `.env` settings below — no code change |

### Settings (`.env`)

| Setting | Default | Effect |
|---|---|---|
| `ANALYST_MODEL` | `OPENAI_MODEL` | agent model (OpenRouter id) — the biggest speed lever |
| `ANALYST_REASONING` | `off` | hidden reasoning: off / low / medium / high / empty. Off is 3–6× faster |
| `ANALYST_TEMPERATURE` | `0.2` | a little sampling stops repetition loops of identical tool calls |
| `ANALYST_MAX_TOKENS` | `3000` | per LLM turn; final answers use ~1.5k |
| `ANALYST_MAX_STEPS` | `6` | agent turns before it must finish (+2 per revision round) |
| `ANALYST_CRITIC` | `llm` | `llm` (rules + LLM review), `rules`, `off` |
| `ANALYST_CRITIC_MODEL` | `OPENAI_FAST_MODEL`, then agent model | reviewer model |
| `ANALYST_MAX_CRITIQUES` | `1` | revision rounds the critic may request (the LLM review itself runs once) |
| `ANALYST_MAX_ROWS` / `ANALYST_QUERY_TIMEOUT` | `500` / `90` s | per `run_sql` |
| `ANALYST_QUICK_MODEL` | empty = agent model | a faster tool-calling model used only by **Quick** answers |
| `KPI_EMBEDDING_MODEL` | empty = off | optional local sentence-transformers model added to the KPI search index (§4.6); nothing is downloaded |
| `DATA_MODE` | `real` | `real` = company database `DB_NAME`; `demo` = synthetic data only, in `DEMO_DB_NAME` (§4.7). Restart the backend after a change |
| `DEMO_DB_NAME` | `ALI_DEMO` | the demo database; must differ from `DB_NAME` (the app refuses otherwise) |

### Answer modes (chosen per question in the UI, `mode` in `/api/analyze`)

| | Quick | Standard (= the settings above) | Deep analysis |
|---|---|---|---|
| Agent turns | max 3 | `ANALYST_MAX_STEPS` | `ANALYST_MAX_STEPS` + 4 |
| Instruction | one query, headline + 2-3 numbers | 1-2 queries, 3-5 findings, short interpretation | main KPI + 1-3 driver queries (DIAGNOSTIC COMPANIONS), previous-period comparison, 5-8 findings, causes as hypotheses, caveats |
| Self-check | code rules only, no revision round | `ANALYST_CRITIC`, `ANALYST_MAX_CRITIQUES` | rules + LLM review, up to 2 revision rounds |
| Model | `ANALYST_QUICK_MODEL` or the agent model | agent model | agent model |

`MODES`, `MODE_PROMPTS` and the per-mode `limits` live in `react_analyst.py`; the mode travels in `AnalystState.mode`, so one
compiled graph serves all three. The UI remembers the user's choice and offers "Analyze in depth" under Quick/Standard answers.

---

## 3. Tools (`src/tools/telecom_toolkit.py`)

Shared by the graph (in-process) and the MCP server (`python -m src.mcp_server`, stdio or `--http PORT`).

| Tool | Returns |
|---|---|
| `search_kpis(query, technology, vendor, grain, time_grain, places)` | matching tables (operator, technology, vendor, grain, time grain, dates, dims, entity key, missing days, **NOTE lines**) and KPI columns (family, unit, aggregation, better-when, weight, valid range, observed range); derived-KPI definitions; place spellings. Operator words (ایرانسل, همراه اول, MTN, MCI, operator…) rank the operator tables first; without them the MCI tables rank first. |
| `find_places(names, tables)` | province / city / RNC / BSC → spelling stored in each table; cities are filtered with `[city]`, never the province; vendor footprint |
| `describe_table(table)` | all usable columns, coverage, province values |
| `list_tables(...)`, `data_coverage()` | table menu; loaded dates per table |
| `run_sql(sql)` | read-only guard (SELECT/WITH only, catalog tables only, no DECLARE/INTO/system objects), row limit, timeout; returns rows, stats, warnings (NULL-first rankings, 0 rows, truncation) |

### 3.1 Role of the MCP server

The web app does **not** go through MCP. The graph calls `TelecomToolkit` in-process, and `run_sql` sends SQL
straight to SQL Server through the connection pool (read-only guard first). That is the fastest path:
no extra process, no protocol overhead.

`src/mcp_server` exposes the **same toolkit** (same catalog, same guards) to any MCP-compatible client,
so it can ask the database with the identical semantic layer. It runs only when you start it
(`python -m src.mcp_server` or `--http 8765`); the app never needs it.
Making the app call its own MCP server would only add latency; keep it as an external interface.

---

## 4. Semantic layer

* `semantic/telecom_kpi_catalog.yaml` — MCI vendor tables, generated in `D:\20260609` (generate → enrich → copy).
* `semantic/operator_catalog.yaml` — MTN + comparison tables, generated by `scripts/load_operator_data.py`.
  Merged automatically by `load_telecom_catalog()` (`SUPPLEMENT_CATALOGS` in `src/semantic/telecom.py`).

Each metric carries: description, family, unit, default aggregation, better-when, weight column,
aliases (English + Persian), valid range, observed profile. Each operator table carries **analysis
notes** that `search_kpis` prints for the agent.

### 4.1 `telecom.mtn_province_daily` (sheet MTN_DATA) — MTN Irancell only

| Column | Meaning | Unit | Aggregate |
|---|---|---|---|
| `cs_traffic_total_erl` | total CS voice = 2G + 3G + VoLTE (verified exactly) | Erlang | SUM |
| `cs_traffic_2g_erl`, `cs_traffic_3g_erl`, `volte_traffic_erl` | voice per technology | Erlang | SUM |
| `payload_total_gb` | total data = 2G + 3G + 4G FDD + 4G TDD + 5G (verified exactly) | GB | SUM |
| `payload_2g_gb`, `payload_3g_gb`, `payload_5g_gb` | data per technology | GB | SUM |
| `payload_4g_fdd_gb` | 4G FDD = mobile phones ("MTN Mobile") | GB | SUM |
| `payload_4g_tdd_gb` | 4G TDD = fixed-wireless modems / TD-LTE ("MTN Modem") | GB | SUM |
| `payload_4g_gb` | FDD + TDD (computed at load) | GB | SUM |
| `dl_user_thr_4g_fdd_kbps` | 4G FDD DL user throughput (QCI9); identical to the sheet's `Throughput_4G_kbs` | kbps | weighted by `payload_4g_fdd_gb` |
| `dl_user_thr_4g_tdd_kbps` | 4G TDD DL user throughput | kbps | weighted by `payload_4g_tdd_gb` |
| `dl_thr_2g_kbps`, `dl_thr_3g_hsdpa_kbps` | 2G EDGE / 3G HSDPA DL throughput | kbps | weighted by tech payload |
| `dl_cell_mac_thr_5g_kbps` | 5G **cell** MAC DL throughput (not per user) | kbps | weighted by `payload_5g_gb` |

### 4.2 `telecom.operator_compare_daily` (sheet MCIMTN_C) — MTN Irancell vs MCI

| Column | Meaning | Unit |
|---|---|---|
| `mtn_payload_total_pb` / `mci_payload_total_pb` | total data payload, all technologies (like-for-like) | PB |
| `mtn_mobile_payload_pb` | MTN without TDD modems | PB |
| `mtn_modem_payload_tb` | MTN TDD modems — **TB**, no MCI equivalent | TB |
| `mtn_cs_traffic_merl` / `mci_cs_traffic_merl` | total CS voice (like-for-like) | million Erlang |
| `mtn_mobile_dl_thr_mbps` / `mci_dl_thr_mbps` | LTE DL user throughput (like-for-like). **MCI has one LTE throughput — no FDD/TDD or mobile/modem split** | Mb/s |
| `mtn_modem_dl_thr_mbps` | MTN TDD modem throughput, no MCI equivalent | Mb/s |
| `is_national` | 1 = national row (province `Iran`, sheet `Country`); it has **no throughput** | — |

Rules the agent follows (from the notes): never add the national row to provinces; national
throughput = payload-weighted average of provinces; weighted averages count weight only where the
metric is not NULL; market share = `100*SUM(mtn)/(SUM(mtn)+SUM(mci))` after aggregation; TB ÷ 1000
before mixing with PB.

### 4.3 Verified facts about the workbook (2026-10 file)

* MCIMTN_C MTN columns = MTN_DATA in other units (99.5 % exact, the rest are later revisions).
* MCI values = the MCI data already in the database: `mci_payload_total_pb` = (2G+3G+4G+5G GB of
  `dbo.IRAN_PS_Province_Daily`)/10⁶; `mci_dl_thr_mbps` = its `4G_User_Throughput_DL_Mbps_Province` (99.7 %).
* Province spellings mapped to the catalog: `ESFEHAN`→Esfahan, `KHORASAN JONOBI`→South Khorasan,
  `KHORASAN SHOMALI`→North Khorasan, `SISTAN&BALOCHESTAN`→Sistan Va Baluchestan,
  `CHAHARMAHAL&BAKHTYARI`→Chahar Mahal Va Bakhtiari, `KOHGILUYEH&BOYER AHMAD`→Kohgiluyeh Va Boyer Ahmad,
  `Country`→Iran, `unknown`→Unknown (150 small MTN rows). Both tables keep `province_source`, `province_fa`, `province_code`.
* 105 duplicate (date, province) rows in MCIMTN_C merged (identical, or differing only by a missing throughput).
* `quality_flag` (NULL = clean): `partial_day` (2026-05-02…04 had 6–8 provinces), `unknown_province`,
  `payload_2g_glitch` (Fars 2024-08-08: 557,410 GB), `low_outlier`/`high_outlier` and `mtn_/mci_…`
  (below 0.35× / above 3× the province's 15-day median — e.g. 2026-01-09, when both operators dropped
  in all provinces). The agent excludes flagged rows from rankings and averages and says how many.
* Missing days: 25 (MTN_DATA), 19 (MCIMTN_C), listed in the catalog coverage.

### 4.4 Loading a new workbook

```powershell
cd D:\AIAgent\ai-data-analyst
python scripts\load_operator_data.py --excel D:\MTN.xlsx --dry-run   # check cleaning and flags
python scripts\load_operator_data.py --excel D:\MTN.xlsx             # replace both tables + catalog
```

Restart the backend afterwards. A new column or province spelling stops the loader with a message
naming it; add it to `MTN_COLUMNS` / `CMP_COLUMNS` / `PROVINCES` and to the metric definitions.

### 4.5 KPI source routing (`semantic/kpi_routing.yaml`) — hand-maintained

Decides **which table answers which question level**. A province or national question (استان‌ها, کشور,
ایران, national…) about payload, throughput or voice traffic is answered from the **province tables**, never
by re-aggregating sector/cell vendor counters (they are per-vendor and give a different number than the
reported province KPI). When a route matches, `search_kpis` prints a `SOURCE ROUTING` block first (with
date ranges added automatically) and ranks sector/cell tables down.

| Question (province / national) | Preferred source | Alternative |
|---|---|---|
| MCI 4G DL throughput | `operator_compare_daily.mci_dl_thr_mbps` (2024-07 → newest) | `IRAN_PS_Province_Daily` 4G throughput (shorter) |
| MCI 5G throughput | `IRAN_PS_Province_Daily` 5G throughput | — |
| MCI total payload | `operator_compare_daily.mci_payload_total_pb` | history: sum of 2G..5G (GB) |
| MCI payload per technology | `IRAN_PS_Province_Daily` | — |
| MCI voice (Erlang) | `operator_compare_daily.mci_cs_traffic_merl` | — |
| MTN 4G throughput | `operator_compare_daily.mtn_mobile_dl_thr_mbps` | `mtn_province_daily.dl_user_thr_4g_fdd_kbps` |
| MTN payload / voice / other technologies | `mtn_province_daily` | compare table totals |

Not routed (sector/cell tables are right): sectors, cells, sites, cities, bands, vendor names, busy hour,
PRB, CQI. Operators: "همراه" alone = MCI, but "همراه با" (= "together with") is ignored; no operator = MCI.

### 4.6 KPI glossary and search index (RAG) — `semantic/kpi_glossary.yaml`, hand-maintained

The generated catalog names columns the way vendors do (`CS_RAB_Setup_Congestion_Rate(Hu_Cell)`) and its definitions are
generic per family. The glossary adds the engineering meaning: ~95 canonical KPIs (CSSR, CDR, E-RAB setup/drop,
HOSR, PRB utilisation, CQI, RTWP, RSSI, VoLTE, EN-DC, availability, ...) with English + Persian names, abbreviations,
a specific definition, formula, better-direction, **related diagnostic KPIs** and the phrasings users type.

* `src/semantic/glossary.py` maps every catalog column to one entry with ordered regex rules on its normalised name
  and technology (table technology, or read from the name for city/operator tables: `L1800_`, `U2100_`, `5G_`...).
  1,181 of 1,191 usable columns are mapped; the rest are raw vendor counters. `primary: true` marks headline KPIs.
* `src/semantic/retriever.py` (`KpiRetriever`, one shared instance per catalog, built at startup in ~2.5 s) indexes
  each column as a document (vendor name words, catalog aliases, glossary name/FA name/abbreviations/definition/
  phrases, table technology/vendor/grain/operator incl. Persian operator names) and scores a question with
  BM25 (EN/FA tokens, plural stemming) + character 3-5-gram TF-IDF (misspellings: "throghput", "تروپوت") and an
  optional dense model (`KPI_EMBEDDING_MODEL`). Scores are absolute: unrelated text stays < 0.1, a KPI match > 0.3.
* `search_kpis` adds `8 × relevance` to its rule score, admits columns found only by the index when relevance ≥ 0.3,
  ranks the technology named in the text first, prints each KPI's meaning (`= LTE downlink user throughput (DL UE THR): ...`)
  and a **DIAGNOSTIC COMPANIONS** block (what to check next for "why" questions; Deep mode uses it).
* `GET /api/kpis/search?q=` serves the same index to the UI's **KPI dictionary** (grouped by canonical KPI, with its
  source tables/columns, dates, units).

Adding a KPI: append an entry to the glossary (put specific patterns before broad ones; first match wins), restart the
backend, and check the mapping with `tests/unit/test_kpi_glossary_modes.py`.

**Table cards** (`tables:` in the same YAML) describe the three province tables — keys, units, national-total
rules, quality rules, and verified SQL recipes — and are printed after the routes, so a straightforward
question needs one query and no `describe_table`. A bare province name (فارس, تهران) also triggers routing;
each routed KPI shows its latest day WITH values (MCI throughput is empty on the compare table's last day).

To change it: edit the YAML (levels, operators, routes → sources with column, unit, weight, filter, note) and
restart the API. Code: `src/semantic/routing.py`; tests: `tests/unit/test_kpi_routing.py`.

### 4.7 Demo data for presentations (`DATA_MODE=demo`) — added 2026-10-25

Real network data may not be shown outside the company, so a synthetic copy exists for demos.
`scripts/make_demo_data.py` builds the database `ALI_DEMO` with the three operator tables under their
real names and columns (`telecom.mtn_province_daily`, `telecom.operator_compare_daily`,
`dbo.IRAN_PS_Province_Daily`), 2024-07-23 → yesterday, and writes `semantic/demo/operator_catalog.yaml`.
Nothing is read from the real tables: province sizes are rough population shares, every level and event
is invented (story in the script's docstring: 5G rollout, Nowruz, outage 2025-11-17, Khuzestan power cuts).
The fake sheets go through the same cleaning and flags as the workbook (`load_operator_data.py`).

| | `DATA_MODE=real` (default) | `DATA_MODE=demo` |
|---|---|---|
| Database | `DB_NAME` (ALI) | `DEMO_DB_NAME` (ALI_DEMO) only |
| Catalog tables | 45 MCI vendor tables + operator tables + history | the 3 demo tables only (`load_telecom_catalog(demo=...)`) |
| SQL guard | catalog tables | the 3 demo tables; three-part names (`ALI.telecom.x`) are refused |
| Agent prompt | unchanged | + `DEMO_NOTE`: vendor/cell/city questions → `no_data` |
| `/api/health` | `"data_mode": "real"` | `"data_mode": "demo"`; the log warns at start-up |

The switch lives only in `.env` (not in the UI). Rebuild or vary the data: `python scripts/make_demo_data.py
[--seed N] [--end YYYY-MM-DD] [--dry-run]`. Tests: `tests/unit/test_demo_mode.py`.

---

## 5. Charts

* Colours: **MTN Irancell = yellow `#F2C200`, MCI = blue `#1F5AA6`** whenever a series name or column
  says mtn / irancell / ایرانسل or mci / hamrah / همراه. One rule in two places:
  `src/tools/chart_style.py` (PNG) and `frontend/app/components/interactive-chart.tsx` (UI).
* Shapes: several series of one KPI across provinces → grouped bars; over dates → one line per series;
  one KPI across 5+ items → bars.
* Relevance (all questions, not only operators): the agent draws a chart only for a trend, a spread
  across 5+ items, the two operators side by side, or a technology/vendor mix — and when the user asks
  for one. No chart for a single value, a single best/worst item ("which province has the lowest
  throughput?"), a short top-3 list, counts, coverage or no-data answers. A code rule drops the chart of any
  best/worst question without a chart request (`chart dropped: best/worst question…`); the critic's review can
  drop other uninformative charts (`chart dropped by review` in checks), and fewer than 3 points never become a chart
  (`MIN_CHART_POINTS` in `telecom_analyst.py`).
* Each chart carries its own rows and colours (`ChartArtifact.columns/rows/colors`), so the UI draws
  exactly what the PNG shows.

---

## 6. Folder map (after the 2026-10-22 cleanup)

```
ai-data-analyst/
  src/
    agents/        react_analyst.py (graph nodes) · telecom_analyst.py (report/insight/chart helpers) · excel_exporter.py
    api/           app.py (FastAPI: /api/analyze, health, conversations, artifacts, e-mail)
    config/        settings.py (.env settings)
    db/            connection.py (SQL Server) · introspect.py
    engine/        text.py, catalog.py, dates.py (normalisation, province aliases, date parsing used by the catalog)
    graph/         builder.py (the graph) · state.py (AnalystState)
    mcp_server/    MCP server over the toolkit
    observability/ LLM factory, LangSmith/Langfuse/Helicone/Braintrust callbacks
    semantic/      telecom.py (catalog index, places, SQL guard) · kpi_names.py · catalog.py
    services/      conversation_store.py · email_sender.py
    tools/         telecom_toolkit.py · chart_style.py · chart_builder.py · excel_report.py · db_query.py
    utils/         language, greeting, sqlfix
  semantic/        telecom_kpi_catalog.yaml · operator_catalog.yaml · kpi_routing.yaml (hand-edited) · catalog.yaml
  scripts/         load_operator_data.py · draw_graph_schematic.py
  frontend/        React + Vite UI
  tests/           unit tests (226)
  docs/            SYSTEM_GUIDE.md (this) · graph_schematic.png · RUN_APPLICATION.md · SESSION_HANDOFF.md · PRODUCT_ROADMAP.md · PERSIAN_UI_TEST_MATRIX.md
  assets/fonts     Vazirmatn for Persian charts
  output/          generated charts and Excel files (git-ignored)
  _archive/        everything no longer used — nothing was deleted
```

`_archive/` holds: old diagrams and screenshots, the stray `=` file, the old README and
SYSTEM_ARCHITECTURE.md, `conf/`, `data/`, `evals/`, `examples/` (e-commerce era), the Streamlit UI,
`src/agents.rar`, the rule-based NLP path (`intent_node`, `query_node`, `answer_node`, `chart_node`,
`engine/intent|templates|answer|followups|schema_info`, `graph/routing.py`), the old
planner/sql_agent/analyst/visualizer/reporter/self_critic agents, their tests, and the 2026-10-22 file
backups. Tracked files were moved with `git mv` (history kept); restore any file by moving it back.

---

## 7. Actions log — 2026-10-22

1. **Read and verified `D:\MTN.xlsx`.** Profiled both sheets; proved how the totals are composed and the
   unit conversions; found that the existing database is MCI (payload and throughput match the history
   table); mapped the different province spellings; found duplicates, partial days, glitches and outlier days.
2. **Loaded SQL Server** (`telecom.mtn_province_daily` 24,690 rows; `telecom.operator_compare_daily`
   25,450 rows; primary keys on date + province; index on province, date) with the re-runnable loader.
3. **Built the semantic layer** `semantic/operator_catalog.yaml` (25 KPI definitions with Persian /
   English aliases, units, aggregation, weights, profiles, coverage, analysis notes) and merged it into
   the catalog; existing tables are now labelled `operator=MCI`.
4. **Search and tools:** operator questions rank operator tables first; derived KPI
   `operator_market_share`; table notes and missing days shown with each table.
5. **Agent prompt:** OPERATORS section (MCI default), relative periods count back from the latest loaded
   date (no refusals), weighted averages only over non-NULL rows, no repeated tool calls, CHARTS rules.
6. **Self-critique:** checks operator-table use, weighted averages within min–max, and decides chart
   keep / drop (an uninformative chart is removed without another agent round).
7. **Charts:** multi-series grouped bars / lines, MTN yellow & MCI blue in PNG and UI, chart carries its own
   data, ≥ 3 points; frontend type-checked and built.
8. **Speed / stability:** agent temperature 0.2 and a 3,000-token cap stop runaway repetition turns;
   duplicate calls across turns are skipped.
9. **Cleanup:** unused files moved to `_archive/` (see §6); package `__init__` files trimmed; tests for
   archived code moved with it; a new README.
10. **Schematic:** `scripts/draw_graph_schematic.py` → `docs/graph_schematic.png`, edges checked against
    the compiled graph.

### Verification (real LLM `xiaomi/mimo-v2.6-flash`, real SQL Server)

| Question | Time | Result |
|---|---|---|
| مقایسه پیلود ایرانسل و همراه اول در استان‌ها در آخرین روز | 34 s | national 40.011 vs 31.301 PB; grouped bars yellow/blue, 30 provinces |
| Which province has the lowest Irancell 4G throughput on the latest day? | 25 s | Khuzestan 7.45 Mbps; **no chart** |
| روند ترافیک صوتی ایرانسل و همراه اول کل کشور در سه ماه اخیر | 17 s | two lines yellow/blue |
| سهم بازار دیتای ایرانسل در هر استان در ماه گذشته | 16 s | 31 provinces, yellow bars |
| سهم VoLTE از ترافیک صوتی ایرانسل در تهران در ماه گذشته | 22 s | 37.5 % |
| Irancell technology mix of data payload in Fars on the latest day | 11 s | 4G FDD 90.1 %, 3G 4.7 %, TDD 3.7 %, 5G 1.5 % |
| throughput ایرانسل و همراه اول در اصفهان هفته گذشته | 21 s | MCI 12.82 vs MTN 9.73 Mbps — checked against independent SQL |
| مقایسه ترافیک صوتی ... در ماه گذشته (through the API) | 24 s | 200 OK, grouped bar chart, Excel |

Unit tests: 206 passed (`python -m pytest tests -q`).

### 7.1 Speed pass — 2026-10-22 (second round)

Measured first: the slowness was not the critic (2–5 s) but **runaway agent turns**. The model emitted the same
tool call 100+ times per turn, so every turn ran to the 3,000-token cap (7–40 s each; one question took 160 s).

1. **Streaming cut** (`invoke_capped`): the turn stops at the first repeated call or after 4 calls.
2. **Prefetched search:** `search_kpis` runs in code on the question before the first LLM turn (one turn less).
3. **Fewer critic loops:** the LLM review runs once per question; after the single revision round only code
   rules re-check. Critic: max 600 tokens, temperature 0. The critic knows "no operator named = MCI" (it
   used to request a needless revision).
4. **Fewer false revisions:** simple arithmetic on two result values (same row / same column) counts as grounded.
5. **Agent limits:** `ANALYST_MAX_STEPS` 8 → 6, max 4 tool calls per turn, 3–5 short findings, one source and
   one method per answer (no alternative views).
6. **Chart rule in code:** best/worst questions never get a chart unless asked.
7. **MCI first:** without operator words the search ranks MCI tables above MTN tables.

| Question | Before | After | Result |
|---|---|---|---|
| PPM سکتورهای تهران | 160 s | 47–52 s | 5.68 GB/MHz, TH2192C 23.7 (same as before) |
| مقایسه پیلود کل ایرانسل و همراه اول در استان‌ها در هفته گذشته | 113 s | 42 s | review caught a 178-day "week" filter in round 1 → fixed |
| کمترین throughput دانلود 4G استان ها | 76 s (answered MTN, drew a chart) | 22 s | MCI, Fars lowest (independent SQL: 8.26 Mbps), no chart |
| which province has the lowest Irancell 4G throughput last week? | 25 s | 10 s | Khuzestan, no chart |
| میانگین throughput همراه اول و ایرانسل در اصفهان در ماه گذشته | — | 52 s | MCI 12.81 vs MTN 9.95 Mbps, all numbers grounded |

Unit tests: 216 passed. Remaining time is mostly the provider's output speed (30–170 tokens/s, varies per call).

### 7.2 Semantic routing — 2026-10-22 (third round)

Problem: "میتونی median تروپوت 4G استانهای ایران رو برای همراه بگی" went to Ericsson cell/sector tables
first (3 wasted queries, 97 s) and never used `operator_compare_daily`.
Fix: `semantic/kpi_routing.yaml` + `src/semantic/routing.py` (§4.5); prompt rules for province questions and
for median (`PERCENTILE_CONT`); "همراه" recognised as MCI. Result: 2 queries on `operator_compare_daily`,
60 s; a sector question ("throughput سکتورهای اصفهان") still uses the sector tables. Tests: 223 passed.

### 7.3 Faster answers from the three province tables — 2026-10-23

Measured: straightforward Irancell / operator questions were answered correctly with ONE query, then sent back
by the number check because the model wrote unit conversions (5,305,509 GB → 5.31 PB, 7,751.6 kbps → 7.75 Mbps)
or two-way shares (70 % / 30 %). Fixes: the grounding check accepts unit steps of 1000 and two-way shares;
table cards with SQL recipes; bare province names route to province tables; the critic knows a bare province
name means the province; catalog numbers (observed ranges) may not be quoted as findings.

| Question | Before | After |
|---|---|---|
| throughput 4G ایرانسل در فارس در ماه گذشته | 12–16 s, a correction round | 14 s, 1 query, passed first time |
| ترافیک صوتی همراه اول و ایرانسل در کل کشور در آخرین روز | 16 s, 4 steps | 9 s, 2 steps |
| سهم 5G از پیلود ایرانسل در کشور در هفته گذشته | 144 s | 17 s |
| پیلود کل ایرانسل در تهران در آخرین روز | 50 s | 20 s of work + one 131 s provider stall (see below) |

Provider stalls: some LLM calls hang until `OPENAI_REQUEST_TIMEOUT` (120 s in `.env`) and are then retried.
Normal turns take ≤ 35 s, so `OPENAI_REQUEST_TIMEOUT=45` would cut a stall to ~45 s. Tests: 226 passed.

### 7.4 Answer modes, KPI glossary + search index, UI fixes — 2026-10-24

1. **Answer modes** Quick / Standard / Deep (§2): request field, per-mode turns, critic and instructions; UI switch,
   mode badge, "Analyze in depth" button, mode-aware loading text; optional `ANALYST_QUICK_MODEL`.
2. **Semantic layer:** KPI glossary (95 KPIs, EN/FA) mapped onto 1,181 catalog columns; hybrid BM25 + char-n-gram
   index used by `search_kpis` and by the new KPI dictionary (§4.6).
3. **UI:** chart tooltip flips below the point when the sticky header leaves no room and aligns inward at the edges;
   long questions wrap everywhere (answer header, history, auto-growing question box); SQL is formatted one clause per
   line, wraps instead of hiding, with Copy / Original buttons; new PRISM logo (prism refracting a beam into three
   rays) and favicon.

Real questions (MIMO via OpenRouter, SQL Server; in-process API):

| Question | Quick | Standard | Deep |
|---|---|---|---|
| کمترین throughput دانلود 4G استان ها در هفته گذشته | 33 s, 1 query, 3 findings (Tehran 10.4 Mbps) | 20 s, 2 queries, LLM-reviewed | 96 s, 4 queries, 7 findings, 1.1k-char diagnosis |
| why do Tehran 4G sectors have low download throughput? | 33 s, 1 query, flagged "unverified" (no revision in Quick) | 45 s, review caught a false date-range claim → fixed | 107 s, 9 queries, 7 findings, chart |
| پیلود کل ایرانسل در تهران در آخرین روز (Quick) | 18 s | | |

Time is dominated by the provider (one 203-token turn took 21 s); Quick saves turns and the LLM review, and a faster
`ANALYST_QUICK_MODEL` is the remaining lever. Tests: 264 passed; frontend type-checked and built.

### 7.5 Period bug fix, verified question library (👍 / 👎) — 2026-10-26

- **"Last 30 days" answered with 30 rows of one day** (seen in Quick mode in the demo): the prompt now says
  `"last N days" = [t] > DATEADD(day, -N, MAX)` and that TOP (n) limits rows, not days. New code check
  `period_problems` (`react_analyst.py`, part of `rule_issues`, so it also runs in Quick mode): a question
  with a relative period (EN/FA, e.g. "last 30 days", "۳۰ روز گذشته", "هفته اخیر") whose queries have no
  DATEADD/DATEDIFF/BETWEEN and whose rows hold one date only is sent back for a fix.
- **Verified question library** (`src/semantic/verified.py`):
  - Each answer carries `answer_id`; the API keeps the last 500 answers (question, mode, headline, SQL) in memory.
  - 👍 → `POST /api/feedback {answer_id, vote: "up"}` → `semantic/verified_examples.yaml` (same question
    approved again replaces the older entry). 👎 needs a comment → `semantic/feedback_candidates.yaml`
    (`status: open`); the owner turns it into a rule in `kpi_routing.yaml` by hand. 👎 never teaches the model.
  - New question → the 2–3 most similar approved examples (idf-weighted word overlap ≥ 0.45, EN/FA
    tokenizer of the KPI search) go into the first prompt as "VERIFIED EXAMPLES" with their SQL; the answer's
    checks list `verified examples used: <ids>`. `GET /api/verified` lists them.
  - Both files are plain YAML: delete an item to forget it. Demo mode uses `semantic/demo/` copies, so
    synthetic and real examples never mix. After an API restart old answers can no longer be voted on (404).
- Tests: `tests/unit/test_verified_library.py`, period test in `test_react_analyst.py`; `tests/conftest.py`
  pins `DATA_MODE=real` (49 tests failed while `.env` was left on demo). 278 passed.

---

## 8. Recommendations (next steps)

1. **Commit the work.** Most of the project is untracked in git (only the initial commit exists). The
   `git mv` renames are staged; run `git add -A` and commit, then push to your remote.
2. **Faster model.** After the speed pass, answers take 10–50 s; most of it is the provider's token speed,
   which varies 30–170 tokens/s on mimo-flash. A faster tool-calling model in `ANALYST_MODEL` (and a small
   one in `ANALYST_CRITIC_MODEL`) is the largest remaining gain. Setting `ANALYST_CRITIC=rules` saves a further
   2–5 s per answer but loses the SQL-meaning review (it caught the wrong "last week" filter).
3. **Number grounding.** Simple arithmetic on two result values is now accepted; anything else is still
   flagged "unverified numbers". Option: a `calc` tool for multi-step arithmetic.
4. **Evaluation set.** Save 30–50 real questions with expected numbers (you have many in
   `dbo.app_analysis_messages`) and run them after every prompt / model change.
5. **Scheduled loading.** When MTN.xlsx is refreshed, run the loader (Windows Task Scheduler) and restart the API.
6. **MCI–MTN like-for-like at technology level.** MCI per-technology payload exists in
   `dbo.IRAN_PS_Province_Daily` (2026-05 → 2026-08) and could be added to the comparison as a view.
7. **3G band mapping** (still open): supply the 1U/2U… → UMTS band mapping for the MCI 3G tables.
8. **Unused dependencies.** `streamlit` and `scipy` remain in requirements only for the archived code;
   remove them once you are sure the archive is not needed.
9. **Frontend:** show the "unverified numbers" and "chart dropped" checks as small badges so reviewers see them.

---

## 9. Next session — planned (agreed 2026-10-23)

1. **Answer modes chosen by the user** — BUILT 2026-10-24 (§2, §7.4). Original plan (switch in the question box, default Quick):
   | | Quick | Standard | Deep analysis |
   |---|---|---|---|
   | Answer | headline + 2–3 numbers | findings + short interpretation | full findings, reasons, drivers, hypotheses, caveats |
   | Queries | 1 | 1–2 | several (KPI + drivers: traffic, PRB, users, availability) |
   | Self-check | code rules only | rules + one LLM review | rules + LLM review + one revision round |
   | Reasoning | off | off | low/medium |
   | Target time | ~5–15 s | ~15–30 s | ~40–90 s |
   Plus a mode label on each answer and an "Analyze in depth" button under Quick answers (re-runs in Deep).
   Build: `mode` field in `/api/analyze` → graph settings (critic, max_steps, reasoning, answer length) + a
   mode line in the prompt; frontend switch. Then time the same questions in all three modes.
2. **Verified question library (👍 / 👎)** — BUILT 2026-10-26 (§7.5). Plan was: 👍 saves question + SQL as a verified example; new questions get
   the 2–3 most similar examples as guidance (faster, consistent). 👎 + comment → candidate rule the owner
   reviews into `semantic/kpi_routing.yaml`. Learn only from 👍, never automatically.
3. **Open decision:** default meaning of "median of provinces" (per province over all days, or across the
   31 provinces on the latest day with values).
4. **Owner action:** set `OPENAI_REQUEST_TIMEOUT=45` in `.env` (stalled LLM calls currently wait 120 s).
