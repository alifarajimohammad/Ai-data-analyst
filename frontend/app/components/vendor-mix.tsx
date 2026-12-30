import { useState } from "react";

export const VENDOR_ORDER = ["Ericsson", "Huawei", "Nokia"] as const;

export type MixRow = { group: string; vendor: string; value: number };

type Hover = { group: string; vendor: string; value: number; share: number; x: number; y: number } | null;

const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });

/** Horizontal 100%-width stacked bars: one row per group, one segment per vendor. */
export function VendorMix({
  rows, unit, onSelect, limit,
}: { rows: MixRow[]; unit: string; onSelect?: (group: string) => void; limit?: number }) {
  const [hover, setHover] = useState<Hover>(null);
  const groups: { name: string; total: number; parts: Record<string, number> }[] = [];
  for (const row of rows) {
    let group = groups.find((g) => g.name === row.group);
    if (!group) { group = { name: row.group, total: 0, parts: {} }; groups.push(group); }
    group.parts[row.vendor] = (group.parts[row.vendor] ?? 0) + row.value;
    group.total += row.value;
  }
  const shown = limit ? groups.slice(0, limit) : groups;
  const max = Math.max(1, ...shown.map((g) => g.total));
  const vendors = VENDOR_ORDER.filter((v) => rows.some((r) => r.vendor === v && r.value > 0));

  return (
    <div className="vendor-mix" onMouseLeave={() => setHover(null)}>
      <div className="mix-legend" aria-label="Vendors">
        {vendors.map((v) => <span key={v}><i className={`vendor-swatch vendor-${v.toLowerCase()}`} />{v}</span>)}
      </div>
      <div className="mix-rows" role="table">
        {shown.map((g) => (
          <div
            className={`mix-row${onSelect ? " clickable" : ""}`}
            key={g.name}
            role="row"
            onClick={() => onSelect?.(g.name)}
            tabIndex={onSelect ? 0 : undefined}
            onKeyDown={(e) => { if (onSelect && (e.key === "Enter" || e.key === " ")) onSelect(g.name); }}
          >
            <span className="mix-label" role="rowheader"><bdi dir="auto">{g.name}</bdi></span>
            <div className="mix-track" role="cell">
              <div className="mix-bar" style={{ width: `${(g.total / max) * 100}%` }}>
                {VENDOR_ORDER.filter((v) => g.parts[v]).map((v) => (
                  <span
                    key={v}
                    className={`mix-segment vendor-${v.toLowerCase()}`}
                    style={{ flexGrow: g.parts[v] }}
                    onMouseMove={(e) => {
                      const box = (e.currentTarget.closest(".vendor-mix") as HTMLElement).getBoundingClientRect();
                      setHover({ group: g.name, vendor: v, value: g.parts[v], share: g.parts[v] / g.total, x: e.clientX - box.left, y: e.clientY - box.top });
                    }}
                  />
                ))}
              </div>
            </div>
            <strong className="mix-total" role="cell">{g.total.toLocaleString()}</strong>
          </div>
        ))}
      </div>
      {hover && (
        <div className="chart-tooltip" style={{ left: hover.x, top: hover.y }}>
          <strong><bdi dir="auto">{hover.group}</bdi> · {hover.vendor}</strong>
          <b>{hover.value.toLocaleString()} {unit}</b>
          <span>{(hover.share * 100).toFixed(1)}% of {compact.format(groups.find((g) => g.name === hover.group)?.total ?? 0)}</span>
        </div>
      )}
    </div>
  );
}
