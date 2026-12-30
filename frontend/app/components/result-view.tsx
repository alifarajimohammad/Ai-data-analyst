import { CheckCircle2, ChevronDown, Code2, Download, FileSpreadsheet, Gauge, HelpCircle, Image, Microscope, Rows3, TimerReset } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { AnalysisResult } from "../types";
import { InteractiveChart } from "./interactive-chart";
import { AnswerFeedback } from "./answer-feedback";
import { EmailReport } from "./email-report";
import { InsightView } from "./insight-view";
import { isolate } from "./rich-text";
import { SqlBlock } from "./sql-block";
import type { Insight } from "../types";

const kpiAliases: Record<string, string> = {
  traffic_2g: "Traffic_2G_GB", traffic_3g: "Traffic_3G_GB", traffic_4g: "Traffic_4G_GB",
  traffic_5g: "Traffic_5G_GB", traffic_total: "Traffic_Total_GB", share_2g: "Share_2G_Pct",
  share_3g: "Share_3G_Pct", share_4g: "Share_4G_Pct", share_5g: "Share_5G_Pct",
  thr_4g: "Thr_4G_Mbps", thr_5g: "Thr_5G_Mbps", sec_payload: "DL_Payload_GB",
  sec_thr: "DL_Thr_Mbps", sec_prb: "PRB_Util_Pct", sec_rrc: "RRC_Connected_User",
};

function BidiText({ children, className }: { children: unknown; className?: string }) {
  return <bdi className={className} dir="auto">{String(children ?? "")}</bdi>;
}

function downloadCsv(rows: Record<string, unknown>[], columns: string[]) {
  const escape = (value: unknown) => `"${String(value ?? "").replaceAll('"', '""')}"`;
  const csv = [columns.map(escape).join(","), ...rows.map((row) => columns.map((column) => escape(row[column])).join(","))].join("\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "analysis-results.csv";
  link.click();
  URL.revokeObjectURL(url);
}

const modeLabels = { quick: "QUICK ANSWER", standard: "STANDARD ANSWER", deep: "DEEP ANALYSIS" } as const;

export function ResultView({ result, question, onClarify, onAsk, onDeepen }: { result: AnalysisResult; question: string; onClarify: (value: string) => void; onAsk?: (value: string) => void; onDeepen?: () => void }) {
  const insight = result.insight && "headline" in result.insight && result.insight.headline ? (result.insight as Insight) : null;
  const qr = result.query_result ?? {};
  const columns = qr.columns ?? [];
  const rows = qr.rows ?? [];
  const rtl = result.language === "fa";
  // readable names for chart legends (analyst/ranking tables carry them)
  const labels: Record<string, string> = Object.assign({}, ...(insight?.tables ?? []).map((table) => table.column_labels ?? {}));
  const period = result.intent?.date_from || result.intent?.date_to
    ? `${result.intent.date_from || "..."} to ${result.intent.date_to || "..."}`
    : "Latest available";

  return (
    <section className="result-stack">
      {result.clarification && (
        <section className="clarification-card" dir={rtl ? "rtl" : "ltr"}>
          <div className="clarification-icon"><HelpCircle /></div>
          <div><p className="eyebrow">CLARIFICATION NEEDED</p><h2>{result.clarification.question}</h2><p>{rtl ? "یک گزینه را انتخاب کنید تا تحلیل دقیق ادامه پیدا کند." : "Choose one option so the analysis can continue precisely."}</p></div>
          <div className="clarification-options">{result.clarification.options.map((option) => <button key={option.value} onClick={() => onClarify(option.value)}><BidiText>{option.label}</BidiText><ChevronDown /></button>)}</div>
        </section>
      )}
      {!result.clarification && <>
      <div className="result-kicker">
        <span><CheckCircle2 /> BRIEFING READY</span>
        {result.mode && !result.is_greeting && <span className={`mode-badge mode-${result.mode}`}>{modeLabels[result.mode]}</span>}
        <i /><BidiText>{question}</BidiText>
      </div>
      {onDeepen && result.mode !== "deep" && !result.is_greeting && !result.failed && (
        <button className="deepen-button" onClick={onDeepen}><Microscope /> Analyze in depth <small>drivers, root cause and caveats</small></button>
      )}
      {insight ? <InsightView result={result} insight={insight} onAsk={onAsk ?? onClarify} /> : (
      <article className="answer-card" dir={rtl ? "rtl" : "ltr"}>
        <div className="answer-heading">
           <div><p className="eyebrow">DECISION BRIEF / VERIFIED</p><h2>What leadership should know</h2></div>
          <div className="elapsed"><TimerReset /> {result.elapsed.toFixed(1)}s</div>
        </div>
        <div className="markdown">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              p({ children }) {
                return <p dir={rtl ? "rtl" : undefined}>{isolate(children, rtl)}</p>;
              },
              li({ children }) {
                return <li dir={rtl ? "rtl" : undefined}>{isolate(children, rtl)}</li>;
              },
              code({ children, className, ...props }) {
                return <code className={className} dir="ltr" {...props}>{children}</code>;
              },
              td({ children, ...props }) {
                return <td {...props}>{rtl ? isolate(children, rtl) : <bdi dir="auto">{children}</bdi>}</td>;
              },
              th({ children, ...props }) {
                return <th {...props}><bdi dir="auto">{children}</bdi></th>;
              },
            }}
          >
            {result.report}
          </ReactMarkdown>
        </div>
      </article>
      )}

      {!result.is_greeting && !insight && (
        <div className="context-grid">
          <div className="context-card"><span><Gauge /> Intelligence mode</span><strong><BidiText>{result.intent?.shape || result.intent?.method || "Direct answer"}</BidiText></strong></div>
          <div className="context-card"><span><Rows3 /> Evidence records</span><strong>{(qr.row_count ?? rows.length).toLocaleString()}</strong></div>
          <div className="context-card"><span><CheckCircle2 /> Decision horizon</span><strong>{period}</strong></div>
        </div>
      )}

      {result.answer_id && !result.is_greeting && !result.failed && <AnswerFeedback key={result.answer_id} answerId={result.answer_id} rtl={rtl} />}
      {!result.is_greeting && <EmailReport question={question} report={result.report} attachments={[result.excel_url, ...result.charts.map((chart) => chart.url)].filter(Boolean).map((url) => url.split("/").pop()!)} />}

      {result.charts.length > 0 && (
        <section className="visual-section">
          <div className="section-heading"><div><p className="eyebrow">VISUAL EVIDENCE</p><h2>The signal behind the answer</h2></div><span>{result.charts.length} {result.charts.length === 1 ? "view" : "views"}</span></div>
          <div className="chart-grid">
            {result.charts.map((chart, index) => (
              <figure className="chart-card" key={`${chart.url}-${index}`}>
                 <div className="chart-top"><div><span><BidiText>Interactive {chart.chart_type}</BidiText></span><h3><BidiText>{chart.title || "Analysis chart"}</BidiText></h3></div><a href={chart.url} download aria-label="Download chart as PNG"><Image /><span>PNG</span></a></div>
                <InteractiveChart columns={chart.columns?.length ? chart.columns : columns} rows={chart.rows?.length ? chart.rows : rows} title={chart.title} labels={labels} colors={chart.colors} series={chart.series?.length ? chart.series : (result.intent.kpis ?? []).map((key) => kpiAliases[key]).filter(Boolean)} />
                {chart.description && <figcaption><BidiText>{chart.description}</BidiText></figcaption>}
              </figure>
            ))}
          </div>
        </section>
      )}

      {!result.is_greeting && !insight && (
        <section className="evidence-card">
          <div className="evidence-title"><div><Code2 /><span><strong>Evidence ledger</strong><small>Query, source records, and export files</small></span></div><div className="evidence-seal"><CheckCircle2 /> Traceable</div></div>
          <details>
            <summary>Open technical details</summary>
            {qr.sql && <SqlBlock sql={qr.sql} />}
            {rows.length > 0 && (
              <div className="table-wrap">
                <table><thead><tr>{columns.map((column) => <th key={column}><BidiText className="technical-token">{column}</BidiText></th>)}</tr></thead><tbody>{rows.slice(0, 100).map((row, index) => <tr key={index}>{columns.map((column) => <td key={column}><BidiText>{row[column]}</BidiText></td>)}</tr>)}</tbody></table>
              </div>
            )}
            <div className="download-row">
              {rows.length > 0 && <button onClick={() => downloadCsv(rows, columns)}><Download /> CSV data</button>}
              {result.excel_url && <a href={result.excel_url} download><FileSpreadsheet /> Excel report</a>}
            </div>
          </details>
        </section>
      )}

      {result.errors.length > 0 && <div className="error-card"><strong>Analysis notes</strong>{result.errors.map((error) => <p key={error}>{error}</p>)}</div>}
      </>}
    </section>
  );
}
