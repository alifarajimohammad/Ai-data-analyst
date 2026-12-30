import { useState } from "react";
import { VENDOR_ORDER } from "./vendor-mix";

type Row = { label: string; vendor: string; value: number; detail?: string };

/** Ranked horizontal bars labelled by the network object (site/sector/cell), coloured by vendor. */
export function RankingBars({ rows, unit, entity }: { rows: Row[]; unit: string; entity: string }) {
  const [hover, setHover] = useState<(Row & { x: number; y: number; rank: number }) | null>(null);
  const max = Math.max(1, ...rows.map((r) => r.value));
  const vendors = VENDOR_ORDER.filter((v) => rows.some((r) => r.vendor === v));

  return (
    <div className="ranking-bars vendor-mix" onMouseLeave={() => setHover(null)}>
      <div className="mix-legend" aria-label="Vendors">
        {vendors.map((v) => <span key={v}><i className={`vendor-swatch vendor-${v.toLowerCase()}`} />{v}</span>)}
      </div>
      <ol className="rank-list">
        {rows.map((row, index) => (
          <li key={`${row.label}-${index}`} className="rank-row">
            <span className="rank-number">{index + 1}</span>
            <span className="rank-name">
              <bdi className="technical-token">{row.label}</bdi>
              {row.detail && <small><bdi dir="auto">{row.detail}</bdi></small>}
            </span>
            <span className="rank-track">
              <span
                className={`rank-bar vendor-${row.vendor.toLowerCase()}`}
                style={{ width: `${(row.value / max) * 100}%` }}
                onMouseMove={(e) => {
                  const box = (e.currentTarget.closest(".ranking-bars") as HTMLElement).getBoundingClientRect();
                  setHover({ ...row, rank: index + 1, x: e.clientX - box.left, y: e.clientY - box.top });
                }}
              />
            </span>
            <strong className="rank-value">{row.value.toLocaleString(undefined, { maximumFractionDigits: 1 })}</strong>
          </li>
        ))}
      </ol>
      {hover && (
        <div className="chart-tooltip" style={{ left: hover.x, top: hover.y }}>
          <strong>#{hover.rank} {entity} {hover.label}</strong>
          <span>{hover.vendor}{hover.detail ? ` · ${hover.detail}` : ""}</span>
          <b>{hover.value.toLocaleString(undefined, { maximumFractionDigits: 2 })} {unit}</b>
        </div>
      )}
    </div>
  );
}
