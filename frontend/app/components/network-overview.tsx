import { Antenna, Building2, Layers, MapPinned, RadioTower } from "lucide-react";
import { useEffect, useState } from "react";
import type { NetworkOverview as Overview } from "../types";
import { VendorMix, type MixRow } from "./vendor-mix";

const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });

export function NetworkOverview({ onAsk }: { onAsk: (question: string) => void }) {
  const [data, setData] = useState<Overview | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    fetch("/api/network/overview")
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then(setData)
      .catch(() => setFailed(true));
  }, []);

  if (failed) return null;
  if (!data) return <section className="network-overview loading-skeleton" aria-busy="true" />;

  const techRows: MixRow[] = data.technologies.flatMap((t) =>
    Object.entries(t.vendors).map(([vendor, value]) => ({ group: t.technology, vendor, value })));
  const provinceRows: MixRow[] = data.provinces.slice(0, 12).flatMap((p) =>
    Object.entries(p.vendors).map(([vendor, value]) => ({ group: p.name, vendor, value })));
  const lte = data.technologies.find((t) => t.technology === "4G");
  const nr = data.technologies.find((t) => t.technology === "5G");

  const tiles = [
    { icon: Antenna, label: "Radio cells", value: data.totals.cells, note: "2G · 3G · 4G · 5G" },
    { icon: Layers, label: "4G cells", value: lte?.cells ?? 0, note: `${compact.format(data.totals.sectors_4g)} sectors` },
    { icon: RadioTower, label: "5G cells", value: nr?.cells ?? 0, note: `${Object.keys(nr?.vendors ?? {}).join(" · ")}` },
    { icon: MapPinned, label: "Provinces", value: data.totals.provinces, note: `${data.totals.vendors.length} vendors` },
    { icon: Building2, label: "KPIs governed", value: data.catalog.usable_metrics, note: `${data.catalog.tables} source tables` },
  ];

  return (
    <section className="network-overview">
      <div className="overview-heading">
        <div>
          <p className="eyebrow">NETWORK AT A GLANCE</p>
          <h2>One network, three vendors, four technologies</h2>
        </div>
        <span className="as-of"><i /> Data as of {data.as_of}</span>
      </div>

      <div className="stat-tiles">
        {tiles.map(({ icon: Icon, label, value, note }) => (
          <div className="stat-tile" key={label}>
            <span><Icon /> {label}</span>
            <strong>{value.toLocaleString()}</strong>
            <small>{note}</small>
          </div>
        ))}
      </div>

      <div className="overview-grid">
        <article className="overview-card">
          <header><div><p className="eyebrow">VENDOR MIX</p><h3>Cells by technology</h3></div></header>
          <div className="tech-mix">
            <VendorMix rows={techRows} unit="cells" onSelect={(tech) => onAsk(`How many ${tech} cells do we have per vendor?`)} />
          </div>
          <div className="vendor-shares">
            {data.totals.vendors.map((vendor) => {
              const cells = data.technologies.reduce((sum, t) => sum + (t.vendors[vendor] ?? 0), 0);
              return (
                <div key={vendor}>
                  <span><i className={`vendor-swatch vendor-${vendor.toLowerCase()}`} />{vendor}</span>
                  <strong>{((cells / data.totals.cells) * 100).toFixed(1)}%</strong>
                  <small>{cells.toLocaleString()} cells</small>
                </div>
              );
            })}
          </div>
          <p className="card-note">Each cell belongs to exactly one vendor, so segments add up to the technology total. Select a technology to break it down.</p>
        </article>
        <article className="overview-card">
          <header><div><p className="eyebrow">FOOTPRINT</p><h3>Largest provinces</h3></div><small>Select a province to analyse it</small></header>
          <VendorMix rows={provinceRows} unit="cells" onSelect={(province) => onAsk(`Which vendors serve ${province}?`)} />
        </article>
      </div>
    </section>
  );
}
