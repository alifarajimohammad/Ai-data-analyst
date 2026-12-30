import { useRef, useState } from "react";

type Props = {
  columns: string[];
  rows: Record<string, unknown>[];
  title: string;
  series?: string[];
  labels?: Record<string, string>;
  colors?: Record<string, string>;
};

type Point = { x: number; y: number; label: string; value: number; series: string };
type Hover = Point & { below: boolean; align: "left" | "center" | "right" };

const TOOLTIP_HEIGHT = 96; // px, room the tooltip needs above a point before it flips below
type Line = { name: string; values: (number | null)[] };

const colors = ["#1e559a", "#d4a255", "#438b8f", "#815d91", "#c4553d", "#5b8c3a", "#7a7f87", "#b0447e"];
// Operator comparisons: MTN Irancell is always yellow, MCI always blue (same rule as src/tools/chart_style.py)
const MTN_COLOR = "#F2C200";
const MCI_COLOR = "#1F5AA6";

function operatorColor(name: string) {
  if (/(^|[^a-z])(mtn|irancell)|ایرانسل|ایران سل/i.test(name)) return MTN_COLOR;
  if (/(^|[^a-z])(mci|hamrah)|همراه/i.test(name)) return MCI_COLOR;
  return undefined;
}

function numericValue(value: unknown) {
  if (value === null || value === undefined || value === "") return null;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export function InteractiveChart({ columns, rows, title, series = [], labels: names = {}, colors: fixed = {} }: Props) {
  const [hovered, setHovered] = useState<Hover | null>(null);
  const box = useRef<HTMLDivElement>(null);
  // Place the tooltip where it stays readable: below the point when the sticky header (or the
  // top of the window) leaves no room above it, and aligned inward near the left/right edges.
  function show(point: Point) {
    const rect = box.current?.getBoundingClientRect();
    let below = point.y / height < 0.3;
    if (rect) {
      const pointTop = rect.top + (point.y / height) * rect.height;
      const header = document.querySelector(".topbar")?.getBoundingClientRect().bottom ?? 0;
      below = pointTop - TOOLTIP_HEIGHT - 12 < Math.max(header, 0) + 8;
    }
    const fx = point.x / width;
    setHovered({ ...point, below, align: fx < 0.16 ? "left" : fx > 0.84 ? "right" : "center" });
  }
  // Label bars with the network object (sector/site/cell) when the result has one: people look
  // objects up by name in their own tools; vendor is context, not the axis.
  const textColumns = columns.filter((column) => rows.some((row) => row[column] !== null && row[column] !== undefined && numericValue(row[column]) === null));
  const dateColumn = textColumns.find((column) => /^(date|day|hour|time|datetime)$/i.test(column));
  // Long-format time series (Date, NE, value): one line per province/sector/vendor, never one
  // line through all rows, which would mix the places into a single zig-zag series.
  const groupColumn = dateColumn
    ? textColumns.find((column) => column !== dateColumn && new Set(rows.map((row) => String(row[column] ?? ""))).size > 1)
    : undefined;
  const entityColumn = textColumns.find((column) => /^(sector|site|cell|cell_name|elementid1|enodeb|seg)$/i.test(column))
    ?? textColumns.find((column) => /sector|site|cell/i.test(column));
  const labelColumn = groupColumn ? dateColumn! : entityColumn ?? textColumns.find((column) => !/^(vendor|technology)$/i.test(column)) ?? textColumns[0] ?? columns[0];
  const preferredColumns = series.filter((column) => columns.includes(column));
  const valueColumns = (preferredColumns.length ? preferredColumns : columns)
    .filter((column) => column !== labelColumn && column !== groupColumn && rows.some((row) => numericValue(row[column]) !== null))
    .slice(0, 4);
  if (!rows.length || !valueColumns.length) return null;

  let labels: string[];
  let lines: Line[];
  let barValues: (number | null)[] | null = null;
  let barName = "";
  if (groupColumn) {
    labels = Array.from(new Set(rows.map((row) => String(row[labelColumn] ?? "")))).sort();
    const position = new Map(labels.map((label, index) => [label, index]));
    const groups = Array.from(new Set(rows.map((row) => String(row[groupColumn] ?? ""))));
    lines = groups.flatMap((group) => valueColumns.map((column) => {
      const values: (number | null)[] = labels.map(() => null);
      rows.filter((row) => String(row[groupColumn] ?? "") === group).forEach((row) => {
        values[position.get(String(row[labelColumn] ?? ""))!] = numericValue(row[column]);
      });
      return { name: valueColumns.length > 1 ? `${group} · ${column}` : group, values };
    })).slice(0, colors.length);
  } else {
    labels = rows.map((row, index) => String(row[labelColumn] ?? index + 1));
    const dual = valueColumns.length === 2 && valueColumns.some((column) => /traffic|payload/i.test(column)) && valueColumns.some((column) => /thr|throughput/i.test(column));
    const barColumn = dual ? valueColumns.find((column) => /traffic|payload/i.test(column)) : undefined;
    if (barColumn) {
      barName = barColumn;
      barValues = rows.map((row) => numericValue(row[barColumn]));
    }
    lines = valueColumns.filter((column) => column !== barColumn).map((column) => ({ name: column, values: rows.map((row) => numericValue(row[column])) }));
  }
  if (!dateColumn && !barValues && lines.length === 1) {
    // one KPI across cells/sectors/provinces: a ranking reads as bars, not as a trend line
    barName = lines[0].name;
    barValues = lines[0].values;
    lines = [];
  }
  // several series of the same KPI across categories (e.g. MTN vs MCI per province): grouped bars
  let barGroups: Line[] = [];
  if (!dateColumn && !barValues && lines.length > 1) {
    barGroups = lines;
    lines = [];
  }
  const dualAxis = barValues !== null && lines.length > 0;

  const width = 900;
  const height = 390;
  const margin = { top: 25, right: dualAxis ? 76 : 26, bottom: 66, left: 76 };
  const innerWidth = width - margin.left - margin.right;
  const innerHeight = height - margin.top - margin.bottom;
  const finite = (values: (number | null)[]) => values.filter((value): value is number => value !== null);
  const values = barValues ? finite(barValues) : [...barGroups, ...lines].flatMap((line) => finite(line.values));
  const minValue = Math.min(0, ...values);
  const maxValue = Math.max(...values, minValue + 1);
  const range = maxValue - minValue || 1;
  const x = (index: number) => margin.left + (labels.length === 1 ? innerWidth / 2 : index * innerWidth / (labels.length - 1));
  const y = (value: number) => margin.top + (maxValue - value) * innerHeight / range;
  const ticks = Array.from({ length: 5 }, (_, index) => maxValue - index * range / 4);
  const secondaryMax = Math.max(...lines.flatMap((line) => finite(line.values)), 1);
  const secondaryY = (value: number) => margin.top + (secondaryMax - value) * innerHeight / secondaryMax;
  const colorFor = (name: string, index: number) => fixed[name] ?? operatorColor(name) ?? operatorColor(names[name] ?? "") ?? colors[index % colors.length];
  const lineColor = (index: number) => colorFor(lines[index]?.name ?? "", dualAxis ? index + 1 : index);
  const barColor = colorFor(barName, 0);
  const legend = [
    ...(barValues ? [{ name: barName, color: barColor, bar: true }] : []),
    ...barGroups.map((group, index) => ({ name: group.name, color: colorFor(group.name, index), bar: true })),
    ...lines.map((line, index) => ({ name: line.name, color: lineColor(index), bar: false })),
  ];

  return (
    <div className="interactive-chart" ref={box} onMouseLeave={() => setHovered(null)}>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Interactive chart: ${title}`}>
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={margin.left} x2={width - margin.right} y1={y(tick)} y2={y(tick)} className="chart-gridline" />
            <text x={margin.left - 13} y={y(tick) + 4} textAnchor="end" className="chart-axis-label">{tick.toLocaleString(undefined, { maximumFractionDigits: 2 })}</text>
          </g>
        ))}
        {dualAxis && ticks.map((_, index) => {
          const tick = secondaryMax - index * secondaryMax / 4;
          return <text key={`right-${index}`} x={width - margin.right + 13} y={secondaryY(tick) + 4} textAnchor="start" className="chart-axis-label chart-axis-secondary">{tick.toLocaleString(undefined, { maximumFractionDigits: 2 })}</text>;
        })}
        {barValues && barValues.map((value, index) => {
          if (value === null) return null;
          const point = { x: x(index), y: y(value), label: labels[index], value, series: barName };
          const barWidth = Math.max(8, Math.min(40, innerWidth / Math.max(labels.length, 1) * .62));
          return <rect key={`bar-${index}`} x={point.x - barWidth / 2} y={point.y} width={barWidth} height={margin.top + innerHeight - point.y} rx="2" className="chart-bar" style={{ fill: barColor }} onMouseEnter={() => show(point)} />;
        })}
        {barGroups.map((group, groupIndex) => {
          const slot = Math.max(6, Math.min(60, innerWidth / Math.max(labels.length, 1) * .78));
          const barWidth = slot / barGroups.length;
          const color = colorFor(group.name, groupIndex);
          return group.values.map((value, index) => {
            if (value === null) return null;
            const left = x(index) - slot / 2 + groupIndex * barWidth;
            const point = { x: left + barWidth / 2, y: y(value), label: labels[index], value, series: group.name };
            return <rect key={`group-${group.name}-${index}`} x={left} y={point.y} width={barWidth * .92} height={margin.top + innerHeight - point.y} rx="2" style={{ fill: color }} onMouseEnter={() => show(point)} />;
          });
        })}
        {lines.map((line, seriesIndex) => {
          const points = line.values.map((value, index) => (
            value === null ? null : { x: x(index), y: dualAxis ? secondaryY(value) : y(value), label: labels[index], value, series: line.name }
          )).filter((point): point is Point => point !== null);
          const color = lineColor(seriesIndex);
          return (
            <g key={line.name}>
              <polyline points={points.map((point) => `${point.x},${point.y}`).join(" ")} fill="none" stroke={color} strokeWidth="3" strokeLinejoin="round" />
              {points.map((point) => <circle key={`${line.name}-${point.label}`} cx={point.x} cy={point.y} r="7" fill="transparent" stroke="transparent" onMouseEnter={() => show(point)} />)}
              {points.map((point) => <circle key={`dot-${line.name}-${point.label}`} cx={point.x} cy={point.y} r="3.5" fill={color} pointerEvents="none" />)}
            </g>
          );
        })}
        {labels.map((label, index) => {
          const step = Math.max(1, Math.ceil(labels.length / 7));
          if (index % step !== 0 && index !== labels.length - 1) return null;
          return <text key={index} x={x(index)} y={height - 31} textAnchor="middle" className="chart-axis-label">{label.slice(0, 14)}</text>;
        })}
      </svg>
      <div className="chart-legend">{legend.map((item) => <span key={item.name}><i className={item.bar ? "legend-bar" : ""} style={{ background: item.color }} />{names[item.name] ?? item.name}{dualAxis && <small>{item.bar ? "left axis" : "right axis"}</small>}</span>)}</div>
      {hovered && <div className={`chart-tooltip ${hovered.below ? "below" : "above"} align-${hovered.align}`} style={{ left: `${hovered.x / width * 100}%`, top: `${hovered.y / height * 100}%` }}><strong>{names[hovered.series] ?? hovered.series}</strong><span>{hovered.label}</span><b>{hovered.value.toLocaleString(undefined, { maximumFractionDigits: 3 })}</b></div>}
    </div>
  );
}
