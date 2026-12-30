import { ArrowUpRight, BookOpenText, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { KpiDefinition } from "../types";

const examples = ["call drop rate", "سرعت دانلود 4G", "CSSR", "PRB utilization", "دسترس پذیری سلول", "VoLTE", "تداخل آپلینک", "5G accessibility"];

const better: Record<string, string> = { higher: "Higher is better", lower: "Lower is better" };

// Searches /api/kpis/search (glossary + catalog index, EN/FA) as the user types.
export function KpiDictionary({ open, onClose, onAsk }: { open: boolean; onClose: () => void; onAsk: (question: string) => void }) {
  const [query, setQuery] = useState("");
  const [kpis, setKpis] = useState<KpiDefinition[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const q = query.trim();
    if (!q) { setKpis([]); setError(""); return; }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setLoading(true);
      try {
        const response = await fetch(`/api/kpis/search?q=${encodeURIComponent(q)}&limit=12`, { signal: controller.signal });
        if (!response.ok) throw new Error(`KPI search failed (${response.status})`);
        setKpis((await response.json()).kpis ?? []);
        setError("");
      } catch (exception) {
        if (!controller.signal.aborted) setError(exception instanceof Error ? exception.message : "KPI search failed");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, 250);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [query]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <>
      <button className="kpi-scrim" onClick={onClose} aria-label="Close KPI dictionary" />
      <aside className="kpi-drawer" role="dialog" aria-label="KPI dictionary">
        <header>
          <div><BookOpenText /><span><strong>KPI dictionary</strong><small>Meaning, formula and the tables behind every KPI</small></span></div>
          <button className="icon-button" onClick={onClose} aria-label="Close"><X /></button>
        </header>
        <label className="kpi-search">
          <Search />
          <input autoFocus dir="auto" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search a KPI in English or Persian: drop rate, سرعت دانلود, CSSR..." />
        </label>
        {!query.trim() && (
          <div className="kpi-examples">{examples.map((example) => <button key={example} dir="auto" onClick={() => setQuery(example)}>{example}</button>)}</div>
        )}
        {loading && <p className="kpi-status">Searching the semantic layer...</p>}
        {error && <p className="kpi-status kpi-error">{error}</p>}
        {!loading && !error && query.trim() && kpis.length === 0 && <p className="kpi-status">No KPI matches this text. Try another word or an abbreviation.</p>}
        <div className="kpi-results">
          {kpis.map((kpi) => (
            <article className="kpi-card" key={kpi.id}>
              <div className="kpi-title">
                <div>
                  <h3>{kpi.name}</h3>
                  {kpi.name_fa && <p dir="rtl">{kpi.name_fa}</p>}
                </div>
                <div className="kpi-tags">
                  {kpi.abbr.map((a) => <span key={a}>{a}</span>)}
                  {better[kpi.better] && <span className={`kpi-better ${kpi.better}`}>{better[kpi.better]}</span>}
                </div>
              </div>
              {kpi.definition && <p className="kpi-definition">{kpi.definition}</p>}
              {kpi.formula && <p className="kpi-formula"><b>Formula</b><code>{kpi.formula}</code></p>}
              {kpi.related.length > 0 && <p className="kpi-related"><b>Check with</b>{kpi.related.map((r) => <span key={r}>{r}</span>)}</p>}
              <details>
                <summary>{kpi.columns.length} source column{kpi.columns.length === 1 ? "" : "s"}</summary>
                <div className="kpi-columns">
                  {kpi.columns.map((c) => (
                    <div key={`${c.table}.${c.column}`}>
                      <code title={c.source}>{c.table}.[{c.column}]</code>
                      <small>{[c.operator, c.technology, c.vendor, c.grain, c.time_grain === "day" ? "daily" : c.time_grain, c.unit, c.date_from && `${c.date_from} → ${c.date_to}`].filter(Boolean).join(" · ")}</small>
                    </div>
                  ))}
                </div>
              </details>
              <button className="kpi-ask" onClick={() => onAsk(kpi.name)}>Ask about {kpi.abbr[0] ?? kpi.name}<ArrowUpRight /></button>
            </article>
          ))}
        </div>
      </aside>
    </>
  );
}
