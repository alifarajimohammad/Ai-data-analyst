import { Check, Copy, WrapText } from "lucide-react";
import { useState } from "react";

const CLAUSES = [
  "UNION ALL", "UNION", "SELECT", "FROM", "WHERE", "GROUP BY", "HAVING", "ORDER BY",
  "LEFT OUTER JOIN", "LEFT JOIN", "RIGHT JOIN", "INNER JOIN", "FULL OUTER JOIN", "CROSS APPLY", "OUTER APPLY", "JOIN",
];

// One-line SQL from the model -> one clause per line, AND/OR indented. String literals and
// [bracketed names] are left untouched; already formatted SQL (several lines) is kept as written.
export function formatSql(sql: string): string {
  const text = sql.trim();
  if (!text || text.split("\n").length > 3) return text;
  const parts = text.split(/('(?:[^']|'')*'|\[[^\]]*\])/g);
  const clause = new RegExp(`\\s+(${CLAUSES.map((c) => c.replace(/ /g, "\\s+")).join("|")})\\b`, "gi");
  const formatted = parts.map((part, index) => {
    if (index % 2 === 1) return part; // literal or bracketed identifier
    return part
      .replace(clause, (_, keyword: string) => `\n${keyword.toUpperCase().replace(/\s+/g, " ")}`)
      .replace(/\s+(AND|OR)\s+/gi, (_, op: string) => `\n  ${op.toUpperCase()} `)
      .replace(/,\s*(?=\S)/g, ", ");
  }).join("");
  // CTEs: start each "name AS (" on its own line
  return formatted.replace(/\),\s*(\w+)\s+AS\s*\(/gi, "),\n$1 AS (").replace(/^\n+/, "");
}

export function SqlBlock({ sql, title = "SQL" }: { sql: string; title?: string }) {
  const [copied, setCopied] = useState(false);
  const [raw, setRaw] = useState(false);
  const shown = raw ? sql : formatSql(sql);

  async function copy() {
    try {
      await navigator.clipboard.writeText(sql);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch { /* clipboard blocked: the text stays selectable */ }
  }

  return (
    <div className="sql-block" dir="ltr">
      <div className="sql-head">
        <span>{title}</span>
        <div className="sql-actions">
          <button type="button" onClick={() => setRaw(!raw)} title={raw ? "Show formatted SQL" : "Show the SQL as written"}><WrapText />{raw ? "Formatted" : "Original"}</button>
          <button type="button" onClick={copy} title="Copy SQL">{copied ? <Check /> : <Copy />}{copied ? "Copied" : "Copy"}</button>
        </div>
      </div>
      <pre><code>{shown}</code></pre>
    </div>
  );
}
