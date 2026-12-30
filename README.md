# Telecom AI Analyst

Bilingual (Persian / English) AI analyst for mobile-network KPIs: MCI vendor network data (2Gâ€“5G,
cells / sectors / provinces) and the MTN Irancell vs MCI operator benchmark. A LangGraph ReAct agent
searches a semantic KPI catalog, runs read-only SQL on SQL Server, checks its own answer
(self-critique) and returns an expert explanation, evidence tables, charts and Excel.

![graph](docs/graph_schematic.png)

| Read | For |
|---|---|
| [docs/SYSTEM_GUIDE.md](docs/SYSTEM_GUIDE.md) | architecture, graph nodes and how to change them, data and KPI definitions, charts, actions log, recommendations |
| [docs/RUN_APPLICATION.md](docs/RUN_APPLICATION.md) | install, start backend + frontend, settings, MCP server |
| [docs/SESSION_HANDOFF.md](docs/SESSION_HANDOFF.md) | history of changes and open items |

Quick start (two terminals):

```powershell
python -m uvicorn src.api.app:app --port 8000
cd frontend; npm run dev
```

Tests: `python -m pytest tests -q`. Operator data: `python scripts\load_operator_data.py --excel D:\MTN.xlsx`.
