# Learning Guide: how to understand and modify this project

`SYSTEM_GUIDE.md` is the **reference** (what exists). This file is the **path**: the order to read the code,
what to skip, exercises that make it click, and recipes for common changes.

---

## 0. The whole project in one picture

A question becomes **an LLM working in a loop with tools**. Everything else supports that loop: it feeds the
loop knowledge, checks its work, or displays the answer.

```
 Browser (React, frontend/)                     POST /api/analyze {question, mode, previous_intent}
   │                                                      │
   ▼                                                      ▼
 src/api/app.py  _run_analysis()  ── greeting? ──► fixed reply
   │  builds AnalystState(question, language, mode)
   ▼
 LangGraph (src/graph/builder.py)
   ┌───────────┐  tool calls   ┌───────────┐
   │  agent    │ ────────────► │  tools    │  search_kpis / find_places / describe_table / run_sql ...
   │  (LLM)    │ ◄──────────── │ (Python)  │  → TelecomToolkit (src/tools/telecom_toolkit.py)
   └───────────┘  results      └───────────┘          │
        │ final_answer / no_data                      ├─ semantic catalog YAML (what tables/KPIs exist)
        ▼                                             ├─ kpi_routing.yaml (which table for which question)
   ┌───────────┐  "revise" → back to agent            ├─ kpi_glossary.yaml + retriever (KPI search, EN/FA)
   │  critic   │  (code rules + one LLM review)       └─ SQL Server (read-only guard first)
   └───────────┘
        │ pass
        ▼
   ┌───────────┐     ┌────────────────┐
   │ finalize  │ ──► │ excel_exporter │ ──► END   → JSON back to the browser
   └───────────┘     └────────────────┘
   (no LLM: report, insight tiles, chart PNG + data, evidence tables)
```

Remember three ideas and the code becomes readable:

1. **State**: one object, `AnalystState` ([src/graph/state.py](../src/graph/state.py)), travels through the
   graph. Each node returns a *dict of fields to change*; LangGraph merges it in. `messages` and
   `evidence` are **appended** (reducers `add_messages` / `operator.add`); every other field is replaced.
2. **The LLM never touches the database.** It *asks* for tools by name; `tool_node` runs Python
   (`dispatch()`), and the text result goes back to the LLM as a `ToolMessage`.
3. **Knowledge lives in YAML, behaviour lives in prompts.** Most changes are edits to `semantic/*.yaml` or
   to `REACT_SYSTEM` / `CRITIC_SYSTEM` strings, not to Python logic.

---

## 1. Live code vs. legacy code (read this first; it saves hours)

The project grew through several designs. Some old code is still in `src/` because the tests or helpers use
it, even though **the running app does not call it**.

| File | Live (used when the app answers) | Legacy (skip when learning) |
|---|---|---|
| [src/agents/react_analyst.py](../src/agents/react_analyst.py) | **all of it**, the heart of the app | — |
| [src/agents/telecom_analyst.py](../src/agents/telecom_analyst.py) | helpers: `summarize_rows`, `ungrounded_numbers`, `render_chart`, `_analyst_insight`, `_report`, `null_ranking_problems`, `_HEADINGS`, `split_narrative` | `create_telecom_analyst_node` and its inner functions, `PLANNER_SYSTEM`, `NARRATOR_SYSTEM` (the pre-ReAct pipeline; only tests call it) |
| [src/semantic/telecom.py](../src/semantic/telecom.py) | `load_telecom_catalog`, `TelecomCatalog` (tables, metrics, places, `signals`), `check_tables`, term lists | `ranking_plan`, `inventory_plan`, `render_context`, `_voice_ranking_plan` (used by the legacy node and its tests) |
| [src/graph/state.py](../src/graph/state.py) | `AnalystState`: `messages`, `evidence`, `final`, `question`, `language`, `mode`, `report`, `insight`, `charts`, `query_result`, `intent`, `checks` | `AnalysisPlan`, `AnalysisResult`, `SchemaInfo`, `plan`, `analysis`, `sql_retry_count`, most `Intent` fields except `method`, `sql`, `chart`, `analyst_context` |
| `_archive/` | — | everything; never import from it |

Rule of thumb: **if a function is not reachable from `build_graph()` or from `src/api/app.py`, it is not on the
live path.** Check that with a search before you spend time on a function.

---

## 2. Reading order (seven stops)

Do them in order. Each stop names what to read, what to skip and one exercise. Plan about 1–2 hours a stop.

### Stop 1: run it and watch it think
* Start the backend in a **visible** terminal (`python -m uvicorn src.api.app:app --port 8000`) and the
  frontend (`cd frontend; npm run dev`). Ask: `throughput 4G ایرانسل در فارس در ماه گذشته`.
* **Watch the backend log.** Every line maps to code:
  * `ReAct step 1 (3.2s LLM, in=… out=…): ['run_sql']` → `agent()` in react_analyst.py
  * `  tool run_sql q1 (0.4s, … chars)` → `tool_node()` → `run()`
  * `Critic review (2.1s): pass` → `critic()`
* In the UI, open **SQL** and **checks** under the answer. `checks` is the audit trail the nodes append.
* Exercise: ask the same question in Quick, then in Deep mode. Count the steps and queries in the log.

### Stop 2: the graph skeleton (≈100 lines)
* Read [src/graph/builder.py](../src/graph/builder.py) top to bottom, then the 4 `route_after_*` functions
  at the bottom of [react_analyst.py](../src/agents/react_analyst.py#L819).
* Read `AnalystState` in [state.py](../src/graph/state.py) (only the live fields from §1).
* Exercise: in the schematic `docs/graph_schematic.png`, point at each arrow and name the route function
  and the state field it checks (`tool_calls`, `final`, `query_result.rows`).

### Stop 3: the agent loop: `react_analyst.py`, part 1
Read in this order:
1. `REACT_SYSTEM` (the job description the LLM gets). Skim it like a policy document.
2. `build_tools()` + the `*Args` models: these Pydantic models **are** the tool schemas the LLM sees.
   `final_answer`'s fields (`headline`, `findings`, `chart_query` …) are how the LLM "returns" an answer.
3. `create_react_nodes()` → `_task()` (the first message, plus a pre-run `search_kpis`), `agent()`,
   `tool_node()`.
4. `invoke_capped()`: only a speed guard (it stops a turn when the model repeats itself). Skip the details.
* Exercise: add `logger.info("TASK: {}", task.content[:500])` in `_task()`, ask a question, read exactly what
  the LLM receives. Remove it afterwards.

### Stop 4: the tools: [src/tools/telecom_toolkit.py](../src/tools/telecom_toolkit.py)
* `search_kpis()` is the most important tool: it scores tables and columns (rules + the retriever) and prints
  a text menu for the LLM. Read the **output** before the code (exercise below).
* `run_sql()` → `validate_readonly_sql()` ([src/tools/db_query.py](../src/tools/db_query.py)) + `check_tables()`
  → `DatabasePool.execute_query()` ([src/db/connection.py](../src/db/connection.py)).
* Exercise: §3 "Talk to the tools without the LLM".

### Stop 5: the knowledge (semantic layer)
| Read | What it answers | Edited by |
|---|---|---|
| [semantic/kpi_routing.yaml](../semantic/kpi_routing.yaml) | "province question about X → use table Y" | you, by hand |
| [semantic/kpi_glossary.yaml](../semantic/kpi_glossary.yaml) | what a KPI means, EN/FA names, phrasings, related KPIs | you, by hand |
| [semantic/operator_catalog.yaml](../semantic/operator_catalog.yaml) | MTN and comparison tables, columns, units, notes | `scripts/load_operator_data.py` |
| `semantic/telecom_kpi_catalog.yaml` (63k lines) | MCI vendor tables. **Do not read it; search it** | generator in `D:\20260609` |

Code that reads them: [routing.py](../src/semantic/routing.py) (small, read it),
[glossary.py](../src/semantic/glossary.py) (small), [retriever.py](../src/semantic/retriever.py) (BM25 + n-gram
search; read only `search()` and the docstring), [telecom.py](../src/semantic/telecom.py) (`Metric`, `Table`,
`TelecomCatalog.__init__`, `signals`).
* Exercise: pick one route in kpi_routing.yaml, ask a question that should hit it, and find the
  `SOURCE ROUTING` block in the search result (Stop 3's logging, or §3).

### Stop 6: the safety net: critic and finalize (`react_analyst.py`, part 2)
* `rule_issues()` → `_ungrounded()`: "every number in the answer must come from a query result". This is
  why the app does not invent numbers.
* `critic()`: code rules first, then **one** LLM review (`CRITIC_SYSTEM`), then either feedback to the agent or pass.
* `finalize()`: no LLM. It turns `final["args"]` + `evidence` into `report`, `insight`, `charts`.
* Exercise: run `python -m pytest tests/unit/test_react_analyst.py -q`, then read 3 tests. They use a **fake
  LLM**, so they show the exact message flow with no network.

### Stop 7: the UI
* [frontend/src/App.tsx](../frontend/src/App.tsx) `analyze()`: one `fetch("/api/analyze")`, stores the
  result, sends `previous_intent` back next time (this is how follow-up questions work).
* [result-view.tsx](../frontend/app/components/result-view.tsx) → [insight-view.tsx](../frontend/app/components/insight-view.tsx)
  (headline, tiles, findings) → [interactive-chart.tsx](../frontend/app/components/interactive-chart.tsx).
* The shape of the JSON is in [frontend/app/types.ts](../frontend/app/types.ts) and is produced by
  `_serialize_result()` in [app.py](../src/api/app.py). **These two must match**: change one, change the other.
* Exercise: in the browser DevTools → Network, click the `analyze` request and read the JSON response.

---

## 3. Talk to the tools without the LLM (the best learning exercise)

Run this from `D:\AIAgent\ai-data-analyst`. It shows exactly what the LLM sees from each tool, with no LLM
cost and no waiting:

```python
# python -i (interactive), then paste:
from src.config.settings import Settings
from src.db.connection import DatabasePool
from src.semantic.telecom import load_telecom_catalog
from src.tools.telecom_toolkit import TelecomToolkit

s = Settings(); pool = DatabasePool(s.database); pool.open()
tk = TelecomToolkit(pool, load_telecom_catalog())

print(tk.search_kpis(query="throughput 4G ایرانسل فارس", places="فارس"))   # the menu the LLM reads
print(tk.find_places("مشهد"))
print(tk.describe_table("telecom.operator_compare_daily"))
text, result = tk.run_sql("SELECT TOP 3 [date],[province],[mtn_mobile_dl_thr_mbps] "
                          "FROM telecom.operator_compare_daily ORDER BY [date] DESC")
print(text)            # what the LLM gets
print(result.rows)     # what becomes evidence q1
tk.run_sql("DELETE FROM telecom.operator_compare_daily")   # see the read-only guard refuse it
```

The first `search_kpis` call builds the KPI index, so it can take a little while. Later calls are fast.

Other "no LLM" ways in:
* **Tests** (`python -m pytest tests -q`, 264 tests, ~25 s): every test is a small worked example.
* **MCP server** (`python -m src.mcp_server`): connect it to any MCP-compatible client and call the same
  tools by hand.

---

## 4. Recipes: "I want to change X"

Always follow the same loop: **edit → run the related test → restart the backend → ask one real question →
read the log and the `checks`.**

| I want to… | Edit | Then test with |
|---|---|---|
| Teach a new Persian or English word for a KPI ("تروپوت" = throughput) | `phrases` / `aliases` of the entry in `semantic/kpi_glossary.yaml` | `pytest tests/unit/test_kpi_glossary_modes.py` |
| Add a new KPI meaning (CSSR, RTWP…) | new entry in `kpi_glossary.yaml`, with **specific patterns before broad ones** (first match wins) | same as above |
| Force a question type to a certain table | new route in `semantic/kpi_routing.yaml` (`kpi`, `operator`, `families`, `technologies`, `sources`) | `pytest tests/unit/test_kpi_routing.py` |
| Change how the agent behaves (SQL style, finishing, answer length) | `REACT_SYSTEM` or `MODE_PROMPTS` in `react_analyst.py` | ask 3–5 real questions; there is no unit test for prompt quality |
| Make the critic stricter or looser | code: `rule_issues()`; LLM: `CRITIC_SYSTEM`; chart rule: `chart_not_wanted()` | `pytest tests/unit/test_react_analyst.py` |
| Add a computed KPI (ratio of two columns) | `DERIVED_KPIS` in `telecom_toolkit.py` | `pytest tests/unit/test_telecom_catalog.py` |
| Add a new tool | 1) method on `TelecomToolkit`; 2) `*Args` model + line in `build_tools()`; 3) branch in `dispatch()`; 4) mention it under TOOLS in `REACT_SYSTEM`; 5) optional: `@mcp.tool` in `src/mcp_server/server.py` | a test with a fake LLM, copied from `test_react_analyst.py` |
| Add a field to the answer (e.g. "confidence") | `FinalArgs` (LLM fills it) → `finalize()` / `_analyst_insight()` (put it in `insight`) → `frontend/app/types.ts` → `insight-view.tsx` | `npm run build` in `frontend/` (type check) |
| Change chart colours or shapes | `src/tools/chart_style.py` (PNG) **and** `interactive-chart.tsx` (UI): one rule in two places | look at one chart answer |
| Change model, speed or critic mode | `.env` only (`ANALYST_*`, see SYSTEM_GUIDE §2) | restart the backend |
| Load a new MTN.xlsx | `python scripts\load_operator_data.py --excel D:\MTN.xlsx --dry-run`, then without `--dry-run` | `/api/health` |
| Add a node to the graph | function `def x(state, config=None) -> dict` → `graph.add_node` + edges in `build_graph` → `LABELS` in `scripts/draw_graph_schematic.py` | `python scripts\draw_graph_schematic.py` (it checks edges against the compiled graph) |
| Add an API endpoint | a new `@app.get/post` in `src/api/app.py` | `pytest tests/unit/test_api.py` |

### Worked example: add a "calc" tool (SYSTEM_GUIDE recommendation 3)
1. `telecom_toolkit.py`: `def calc(self, expression: str) -> str:` evaluates simple arithmetic safely
   (use the `ast` module, never `eval`).
2. `react_analyst.py`: `class CalcArgs(BaseModel): expression: str`; add
   `("calc", CalcArgs, "Evaluate arithmetic on result values.")` to `specs`; in `dispatch()` add
   `if name == "calc": return toolkit.calc(args.get("expression", "")), None`.
3. `REACT_SYSTEM` → TOOLS: `- calc: multi-step arithmetic on numbers from run_sql results.`
4. Grounding: `_ungrounded()` only trusts `evidence`, so calc results would be flagged. Either store calc
   results in a list on the state, or tell the model to compute in SQL. **This is the kind of knock-on
   effect to look for**: every number check lives in `_ungrounded` / `_allowed_numbers`.

---

## 5. Words you will meet in the code

| Term | Meaning here |
|---|---|
| ReAct | the LLM alternates *reason → act (tool call) → observe (tool result)* until it calls a finishing tool |
| node / edge / route | a Python function in the graph / the arrow between nodes / the function that picks the next arrow |
| tool call / ToolMessage | the LLM's request `{name, args, id}` / the reply carrying the same `id` |
| TERMINAL tools | `final_answer`, `no_data`, `ask_clarification`; calling one ends the loop (`state.final`) |
| evidence `q1, q2…` | every `run_sql` result kept with its SQL; the source of tables, charts, Excel and grounding |
| grounding / ungrounded | a number in the answer that matches (or is simple arithmetic on) a result value / one that does not |
| prefetch | `search_kpis` run in code on the question before the LLM's first turn (saves one turn) |
| catalog / metric / family | the YAML description of tables / one KPI column / its KPI group (`user_throughput`, `payload` …) |
| routing | `kpi_routing.yaml`: which table answers a province or national question |
| glossary / retriever | the human meaning of KPIs / the search index (BM25 + character n-grams) over all columns |
| mode | quick / standard / deep; changes turn budget, critic and instructions (`limits`, `MODE_PROMPTS`) |
| `previous_intent.analyst_context` | the short summary of the last turn sent back for follow-up questions |

---

## 6. Habits that keep changes safe

* Run `python -m pytest tests -q` before and after every change (264 pass today).
* Change **one thing at a time** and test it with 2–3 real questions in Persian and English.
* Keep SQL read-only. The guard is `validate_readonly_sql` + `check_tables`; do not weaken it.
* Keep the frontend type-checked: `cd frontend; npm run build`.
* Before you rely on a function, check that it is on the live path (§1).
* Commit to git after each working change (SYSTEM_GUIDE §8.1: most files are still untracked), so you can
  always go back.

Small inaccuracy in `RUN_APPLICATION.md`: its "focused tests" command names `test_intent.py`,
`test_chart_node.py` and `test_routing.py`, which moved to `_archive/`. Use `test_api.py`,
`test_react_analyst.py` and `test_kpi_routing.py` instead.
