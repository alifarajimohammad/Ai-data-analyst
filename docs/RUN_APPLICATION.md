# Run the AI Data Analyst

These commands are for Windows PowerShell. The backend and frontend must run in two separate
terminal windows.

## First-Time Setup

Install the Python dependencies:

```powershell
cd D:\AIAgent\ai-data-analyst
python -m pip install -r requirements.txt
```

Install the frontend dependencies:

```powershell
cd D:\AIAgent\ai-data-analyst\frontend
npm install
```

Make sure the root `.env` file contains the required SQL Server and language-model configuration.
Do not commit or share this file.

For persistent multi-turn conversations, the SQL Server account must be allowed to create and write
the application-owned tables `dbo.app_analysis_sessions` and `dbo.app_analysis_messages`. If it
cannot, analysis still starts but conversation persistence is disabled.

To enable manual email delivery, add these settings to the root `.env`:

```text
EMAIL_ENABLED=true
EMAIL_SMTP_HOST=smtp.company.com
EMAIL_SMTP_PORT=587
EMAIL_SMTP_USER=service-account@company.com
EMAIL_SMTP_PASSWORD=replace-with-secret
EMAIL_FROM_ADDRESS=service-account@company.com
EMAIL_USE_TLS=true
EMAIL_ALLOWED_DOMAINS=company.com
```

`EMAIL_ALLOWED_DOMAINS` is a comma-separated recipient allowlist. Leave email disabled until the
SMTP account and approved recipient domains are available.

## Demo Data (presentations)

To show the app without company data, switch it to the synthetic demo database in the root `.env`:

```text
DATA_MODE=demo        # real = company database (default)
DEMO_DB_NAME=ALI_DEMO
```

Restart the backend after changing it; `/api/health` then reports `"data_mode": "demo"`. The demo
database is built once with `python scripts/make_demo_data.py` (already done on 2026-10-25). Set
`DATA_MODE=real` to switch back.

## Start the Backend

Open the first PowerShell terminal:

```powershell
cd D:\AIAgent\ai-data-analyst
python -m uvicorn src.api.app:app --reload --port 8000
```

Keep this terminal running. Check the backend status at:

```text
http://127.0.0.1:8000/api/health
```

A healthy response should contain:

```json
{
  "status": "ok",
  "ready": true,
  "error": null
}
```

## Start the Frontend

Open a second PowerShell terminal:

```powershell
cd D:\AIAgent\ai-data-analyst\frontend
npm run dev
```

Keep this terminal running and open:

```text
http://localhost:3000
```

## Stop the Application

Press `Ctrl+C` in both terminal windows.

## Production Build Check

To verify that the frontend compiles successfully:

```powershell
cd D:\AIAgent\ai-data-analyst\frontend
npm run build
```

## Run Tests

Run the backend unit tests:

```powershell
cd D:\AIAgent\ai-data-analyst
python -m pytest tests\unit -v
```

Run the focused conversation, clarification, API, and chart tests:

```powershell
cd D:\AIAgent\ai-data-analyst
python -m pytest tests\unit\test_intent.py tests\unit\test_api.py tests\unit\test_chart_node.py tests\unit\test_routing.py -v
```

Run the telecom analyst tests (catalog, routing, SQL guard, grounding):

```powershell
cd D:\AIAgent\ai-data-analyst
python -m pytest tests\unit\test_telecom_catalog.py tests\unit\test_telecom_analyst.py -v
```

## Telecom Analyst

Every question is answered by a ReAct agent: the LLM searches the KPI catalog, resolves places,
runs read-only SQL, and a self-critique step checks the answer before it is shown. When the
database has nothing that can answer, the reply says so in the user's language and lists the
closest data that exists. The agent reads `semantic/telecom_kpi_catalog.yaml`, which is produced in
`D:\20260609` by:

```powershell
cd D:\20260609
python enrich_catalog.py --copy-to D:\AIAgent\ai-data-analyst\semantic
```

Restart the backend after copying a new catalog. `/api/health` reports `telecom_catalog.valid` and
lists any catalog column that no longer exists in SQL Server.

Optional `.env` settings (defaults shown):

```text
ANALYST_MODEL=            # empty uses OPENAI_MODEL; a faster model shortens answers most
ANALYST_REASONING=off     # off | low | medium | high | empty (provider default); off is much faster
ANALYST_MAX_TOKENS=3000   # raise when reasoning is on
ANALYST_TEMPERATURE=0.2   # stops repetition loops of identical tool calls
ANALYST_MAX_STEPS=6       # tool-calling turns before the agent must answer
ANALYST_CRITIC=llm        # llm (rules + LLM review) | rules | off
ANALYST_CRITIC_MODEL=     # empty uses OPENAI_FAST_MODEL, then ANALYST_MODEL
ANALYST_MAX_CRITIQUES=1   # revision rounds the self-critique may request
ANALYST_MAX_ROWS=500
ANALYST_QUERY_TIMEOUT=90
ANALYST_CATALOG_PATH=     # empty uses semantic/telecom_kpi_catalog.yaml
```

With `xiaomi/mimo-v2.6-flash` through OpenRouter an answer took 11-65 seconds in testing; the
backend log shows each step's LLM time and tokens (`ReAct step ...`) and each tool's time.

### Operator data (MTN Irancell vs MCI)

```powershell
python scripts\load_operator_data.py --excel D:\MTN.xlsx --dry-run   # check
python scripts\load_operator_data.py --excel D:\MTN.xlsx             # load + catalog
```

Restart the backend afterwards. Details: `docs\SYSTEM_GUIDE.md` section 4.

### MCP server

The same tools (search_kpis, find_places, describe_table, list_tables, data_coverage, run_sql) are
available to any MCP client:

```powershell
cd D:\AIAgent\ai-data-analyst
python -m src.mcp_server              # stdio (MCP client config)
python -m src.mcp_server --http 8765  # streamable HTTP at http://127.0.0.1:8765/mcp
```

Generic stdio MCP client config: command `python`, args `["-m", "src.mcp_server"]` (run from the project folder).

## Common Problems

### Backend reports `degraded`

Check the `error` value returned by `/api/health`. Usually this means that the SQL Server cannot be
reached or required `.env` settings are missing.

### Frontend opens but analysis fails

Confirm that the backend is running on port `8000` and that `/api/health` reports `ready: true`.

### Port already in use

Stop the existing process using `Ctrl+C`. The Vite configuration expects the backend on port
`8000`, so changing that port also requires updating the frontend proxy configuration.

### `npm` or `python` is not recognized

Confirm that Node.js and Python are installed and available in the current PowerShell session.
