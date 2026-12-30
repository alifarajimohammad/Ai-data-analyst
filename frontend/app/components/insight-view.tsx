import { ArrowUpRight, BadgeCheck, Bot, Cpu, FileSpreadsheet, Lightbulb, ListChecks, ShieldAlert, Sparkles, TimerReset } from "lucide-react";
import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { AnalysisResult, Insight } from "../types";
import { VendorMix } from "./vendor-mix";
import { RankingBars } from "./ranking-bars";
import { RichText, isolate } from "./rich-text";
import { SqlBlock } from "./sql-block";

function BidiText({ children }: { children: unknown }) {
  return <bdi dir="auto">{String(children ?? "")}</bdi>;
}

function formatCell(value: unknown) {
  if (typeof value === "number") return Number.isInteger(value) ? value.toLocaleString() : value.toLocaleString(undefined, { maximumFractionDigits: 3 });
  return String(value ?? "");
}

const text = {
  en: {
    brief: "EXECUTIVE BRIEF", findings: "Key findings", interpretation: "Expert interpretation",
    next: "Ask next", evidence: "Evidence", method: "Method, assumptions and SQL", rows: "rows",
    deterministic: "Computed directly · no AI", ai: "AI analyst", verified: "All numbers verified against data",
    unverified: "Unverified numbers", mix: "Vendor mix",
  },
  fa: {
    brief: "خلاصه مدیریتی", findings: "یافته‌های کلیدی", interpretation: "تفسیر کارشناسی",
    next: "پرسش‌های پیشنهادی", evidence: "شواهد", method: "روش، فرض‌ها و SQL", rows: "ردیف",
    deterministic: "محاسبه مستقیم · بدون هوش مصنوعی", ai: "تحلیلگر هوشمند", verified: "همه اعداد با داده تطبیق داده شده‌اند",
    unverified: "اعداد تأییدنشده", mix: "سهم vendorها",
  },
};

export function InsightView({ result, insight, onAsk }: { result: AnalysisResult; insight: Insight; onAsk: (q: string) => void }) {
  const rtl = result.language === "fa";
  const t = text[rtl ? "fa" : "en"];
  const [tab, setTab] = useState(0);
  const table = insight.tables[tab];

  return (
    <article className="insight" dir={rtl ? "rtl" : "ltr"}>
      <header className="insight-header">
        <div className="insight-badges">
          {insight.llm_used
            ? <span className="badge badge-ai"><Bot /> {t.ai}</span>
            : <span className="badge badge-direct"><Cpu /> {t.deterministic}</span>}
          {insight.verified
            ? <span className="badge badge-verified"><BadgeCheck /> {t.verified}</span>
            : <span className="badge badge-warning"><ShieldAlert /> {t.unverified}: {insight.unverified.join(", ")}</span>}
          <span className="badge badge-time"><TimerReset /> {result.elapsed.toFixed(1)}s</span>
        </div>
        <p className="eyebrow">{t.brief}</p>
        <h2 className="insight-headline"><RichText text={insight.headline} rtl={rtl} /></h2>
      </header>

      {insight.tiles.length > 0 && (
        <div className="stat-tiles insight-tiles">
          {insight.tiles.map((tile) => (
            <div className="stat-tile" key={tile.label}>
              <span><RichText text={tile.label} rtl={rtl} /></span>
              <strong>{typeof tile.value === "number" ? tile.value.toLocaleString() : <BidiText>{tile.value}</BidiText>}</strong>
              {tile.unit && <small><BidiText>{tile.unit}</BidiText></small>}
            </div>
          ))}
        </div>
      )}

      {insight.chart?.type === "ranking" && insight.chart.rows.length > 0 && (
        <section className="insight-section">
          <h3><Sparkles /> {rtl ? "رتبه‌بندی" : "Ranking"}</h3>
          <RankingBars rows={insight.chart.rows} unit={insight.chart.unit} entity={insight.chart.entity} />
        </section>
      )}

      {insight.chart?.type === "vendor_mix" && insight.chart.rows.length > 0 && (
        <section className="insight-section">
          <h3><Sparkles /> {t.mix}</h3>
          <VendorMix rows={insight.chart.rows} unit={insight.chart.unit} />
        </section>
      )}

      <div className="insight-columns">
        {insight.findings.length > 0 && (
          <section className="insight-section">
            <h3><ListChecks /> {t.findings}</h3>
            <ul className="finding-list">{insight.findings.map((f, i) => <li key={i}><RichText text={f} rtl={rtl} /></li>)}</ul>
          </section>
        )}
        {insight.interpretation && (
          <section className="insight-section interpretation">
            <h3><Lightbulb /> {t.interpretation}</h3>
            <div className="markdown compact"><ReactMarkdown remarkPlugins={[remarkGfm]} components={{ p: ({ children }) => <p dir={rtl ? "rtl" : undefined}>{isolate(children, rtl)}</p>, li: ({ children }) => <li dir={rtl ? "rtl" : undefined}>{isolate(children, rtl)}</li> }}>{insight.interpretation}</ReactMarkdown></div>
          </section>
        )}
      </div>

      {insight.next_steps.length > 0 && (
        <section className="insight-section">
          <h3><ArrowUpRight /> {t.next}</h3>
          <div className="next-chips">
            {insight.next_steps.map((q) => (
              <button key={q} onClick={() => onAsk(q)}><RichText text={q} rtl={rtl} /><ArrowUpRight /></button>
            ))}
          </div>
        </section>
      )}

      {insight.tables.length > 0 && (
        <section className="insight-section evidence-tabs">
          <h3>{t.evidence}</h3>
          {insight.tables.length > 1 && (
            <div className="tab-row" role="tablist">
              {insight.tables.map((tb, i) => (
                <button key={i} role="tab" aria-selected={i === tab} className={i === tab ? "active" : ""} onClick={() => setTab(i)}>
                  <RichText text={tb.title} rtl={rtl} /> <small>{tb.row_count} {t.rows}</small>
                </button>
              ))}
            </div>
          )}
          {table && (
            <div className="table-wrap insight-table">
              <table>
                <thead><tr>{table.columns.map((c) => <th key={c} title={c}><RichText text={table.column_labels?.[c] ?? c} rtl={rtl} /></th>)}</tr></thead>
                <tbody>{table.rows.map((row, i) => (
                  <tr key={i}>{table.columns.map((c) => <td key={c} className={typeof row[c] === "number" ? "num" : ""}><BidiText>{formatCell(row[c])}</BidiText></td>)}</tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {result.excel_url && (
        <div className="download-row insight-downloads">
          <a href={result.excel_url} download><FileSpreadsheet /> Excel</a>
        </div>
      )}

      {(insight.sql.length > 0 || insight.assumptions.length > 0) && (
        <details className="method-details">
          <summary>{t.method}</summary>
          {insight.understanding && <p><RichText text={insight.understanding} rtl={rtl} /></p>}
          {insight.assumptions.length > 0 && <ul>{insight.assumptions.map((a, i) => <li key={i}><RichText text={a} rtl={rtl} /></li>)}</ul>}
          {insight.sql.map((q, i) => <SqlBlock key={i} title={q.title} sql={q.sql} />)}
        </details>
      )}
    </article>
  );
}
