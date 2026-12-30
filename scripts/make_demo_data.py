"""Build synthetic MTN Irancell / MCI demo data in a separate database, for presentations.

    python scripts/make_demo_data.py              # DEMO_DB_NAME (ALI_DEMO) + semantic/demo/operator_catalog.yaml
    python scripts/make_demo_data.py --dry-run    # generate and report, write nothing
    python scripts/make_demo_data.py --seed 7     # another random (but repeatable) data set

Then set DATA_MODE=demo in .env and restart the backend; DATA_MODE=real switches back.

Nothing is read from the real tables. Province sizes are rough population shares; every KPI level,
growth rate, outage and seasonal effect below is invented. The tables keep the real names and columns
and go through the same cleaning as the workbook (scripts/load_operator_data.py), so the app runs
unchanged in demo mode.

Tables (in DEMO_DB_NAME only, never in DB_NAME)
-----------------------------------------------
telecom.mtn_province_daily       MTN Irancell per province per day, every technology
telecom.operator_compare_daily   MTN Irancell vs MCI per province per day + national row 'Iran'
dbo.IRAN_PS_Province_Daily       MCI province history (2G/3G/4G/5G payload, 4G/5G throughput)

The invented story
------------------
- Payload grows ~28 %/year, voice falls ~4 %/year while VoLTE takes over; 5G is switched on province
  by province (Tehran first) and its share climbs to ~9 %.
- MCI carries more payload and voice nationally; MTN leads payload in Tehran, Alborz, Esfahan and Qom
  and is faster on 4G in most provinces.
- Nowruz (20 Mar - 3 Apr): Tehran payload drops ~20 %, the Caspian provinces gain ~25 %.
- 2025-11-17: nationwide outage, both operators fall to ~30 % in every province (flagged low_outlier).
- Jun - Aug 2025: power cuts in Khuzestan cut its payload ~15 % and its throughput ~10 %.
- Fridays: more data, less voice.
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from load_operator_data import (  # noqa: E402
    CMP_TABLE,
    MTN_TABLE,
    PROVINCES,
    clean_compare,
    clean_mtn,
    write_catalog,
    write_table,
)

START = date(2024, 7, 23)
OUTAGE = "2025-11-17"
HISTORY = "IRAN_PS_Province_Daily"

# rough population shares (%), not network data
SHARE = {
    "Tehran": 16.0, "Khorasan Razavi": 7.8, "Esfahan": 6.4, "Fars": 6.0, "Khuzestan": 5.8,
    "East Azarbaijan": 4.9, "West Azarbaijan": 4.1, "Mazandaran": 4.0, "Kerman": 3.9,
    "Sistan Va Baluchestan": 3.7, "Alborz": 3.4, "Gilan": 3.1, "Kermanshah": 2.4, "Golestan": 2.3,
    "Hormozgan": 2.3, "Lorestan": 2.2, "Hamedan": 2.1, "Kordestan": 2.0, "Markazi": 1.8, "Ardebil": 1.6,
    "Qazvin": 1.6, "Qom": 1.6, "Yazd": 1.4, "Bushehr": 1.4, "Zanjan": 1.3, "Chahar Mahal Va Bakhtiari": 1.2,
    "North Khorasan": 1.1, "South Khorasan": 0.9, "Semnan": 0.9, "Kohgiluyeh Va Boyer Ahmad": 0.9, "Ilam": 0.7,
}
MTN_LEADS = {"Tehran": 1.12, "Alborz": 1.08, "Esfahan": 1.04, "Qom": 1.03}  # MTN/MCI payload ratio
CASPIAN = ("Mazandaran", "Gilan", "Golestan")
FIRST_5G = ("Tehran", "Esfahan", "Khorasan Razavi", "Fars", "Alborz", "Khuzestan")
SOURCE_SPELLING = {v: k for k, v in PROVINCES.items()}  # catalog name -> workbook spelling


def _grid(end: date) -> pd.DataFrame:
    days = pd.date_range(START, end, freq="D")
    grid = pd.MultiIndex.from_product([days, list(SHARE)], names=["d", "p"]).to_frame(index=False)
    grid["share"] = grid["p"].map(SHARE) / sum(SHARE.values())
    grid["t"] = (grid["d"] - pd.Timestamp(START)).dt.days / 365.25  # years since start
    grid["f"] = grid["t"] / max(grid["t"].max(), 1e-9)  # 0 -> 1 over the period
    return grid


def _season(grid: pd.DataFrame) -> pd.Series:
    """Payload factor shared by both operators: Fridays, Nowruz, Khuzestan power cuts, the outage."""
    d, p = grid["d"], grid["p"]
    factor = pd.Series(1.0, index=grid.index)
    factor[d.dt.dayofweek == 4] *= 1.06
    nowruz = ((d.dt.month == 3) & (d.dt.day >= 20)) | ((d.dt.month == 4) & (d.dt.day <= 3))
    factor[nowruz & (p == "Tehran")] *= 0.8
    factor[nowruz & p.isin(CASPIAN)] *= 1.25
    factor[(p == "Khuzestan") & d.between("2025-06-01", "2025-08-31")] *= 0.85
    factor[d == pd.Timestamp(OUTAGE)] *= 0.3
    return factor


def _rollout(rng: np.random.Generator, end: date, lag: int) -> dict[str, pd.Timestamp]:
    """5G switch-on day per province (some never within the period)."""
    out = {}
    for p in SHARE:
        days = 0 if p == "Tehran" else int(rng.integers(40, 260) if p in FIRST_5G else rng.integers(200, 1000))
        out[p] = pd.Timestamp(START + timedelta(days=days + lag))
    return out


def _noise(rng: np.random.Generator, n: int, sigma: float) -> np.ndarray:
    return rng.lognormal(0.0, sigma, n)


def _null_some(rng: np.random.Generator, values: pd.Series, share: float = 0.03) -> pd.Series:
    return values.mask(rng.random(len(values)) < share)


def build(end: date, seed: int) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Raw MTN_DATA and MCIMTN_C sheets (workbook columns) and the MCI history table."""
    rng = np.random.default_rng(seed)
    g = _grid(end)
    n = len(g)
    season = _season(g)
    friday = g["d"].dt.dayofweek == 4
    outage = g["d"] == pd.Timestamp(OUTAGE)
    khuz_cut = (g["p"] == "Khuzestan") & g["d"].between("2025-06-01", "2025-08-31")
    # per-province character (one draw per province, not per row)
    mtn_ratio = g["p"].map(dict(zip(SHARE, [MTN_LEADS.get(p, round(0.62 + 0.3 * rng.random(), 3)) for p in SHARE])))
    speed_mtn = g["p"].map({p: 0.85 if p == "Tehran" else round(0.85 + 0.35 * rng.random(), 3) for p in SHARE})
    speed_mci = g["p"].map({p: 0.9 if p == "Tehran" else round(0.8 + 0.3 * rng.random(), 3) for p in SHARE})
    thr_dip = np.where(khuz_cut, 0.9, 1.0)
    mtn_5g = g["d"] >= g["p"].map(_rollout(rng, end, 0))
    mci_5g = g["d"] >= g["p"].map(_rollout(rng, end, 45))

    # -- MTN Irancell -------------------------------------------------------------------
    mci_total = 2.0e6 * g["share"] * 1.30 ** g["t"] * season * _noise(rng, n, 0.04)
    mtn_total = 2.0e6 * g["share"] * mtn_ratio * 1.28 ** g["t"] * season * _noise(rng, n, 0.04)
    s2, s3 = 0.004 - 0.002 * g["f"], 0.06 - 0.035 * g["f"]
    s5 = np.where(mtn_5g, 0.01 + 0.08 * g["f"], 0.0)
    tdd = 0.22 - 0.04 * g["f"]
    p2, p3, p5, ptdd = mtn_total * s2, mtn_total * s3, mtn_total * s5, mtn_total * tdd
    pfdd = mtn_total - p2 - p3 - p5 - ptdd
    voice_day = np.where(friday, 0.85, 1.0) * np.where(outage, 0.3, 1.0)
    erl = 5.5e6 * g["share"] * (mtn_ratio ** 0.5) * 0.96 ** g["t"] * voice_day * _noise(rng, n, 0.03)
    volte = erl * (0.25 + 0.25 * g["f"])
    e2, e3 = (erl - volte) * 0.75, (erl - volte) * 0.25
    fdd_thr = 17000 * 1.10 ** g["t"] * speed_mtn * thr_dip * _noise(rng, n, 0.05)
    mtn = pd.DataFrame({
        "time": g["d"], "element": g["p"].map(SOURCE_SPELLING),
        "Erlang_Total": e2 + e3 + volte, "Payload Total": p2 + p3 + pfdd + ptdd + p5,
        "Throughput_4G_kbs": fdd_thr,
        "Erlang_2G": e2, "PAYLOAD_TOTAL_GBYTE_2G": p2, "Throughput_2G": 110 * _noise(rng, n, 0.06),
        "Payload_Total_GByte_3G": p3, "Erlang_3G": e3,
        "Throughput_HS_DC_NodeB_kbps_3G": 3200 * 1.02 ** g["t"] * speed_mtn * _noise(rng, n, 0.05),
        "Erlang_VoLTE": volte,
        "Throughput_UE_QCI9_DL_kbps_FDD": fdd_thr, "Payload_PDCP_Total_Gbyte_FDD": pfdd,
        "Throughput_UE_QCI9_DL_kbps_TDD": 11000 * 1.06 ** g["t"] * speed_mtn * thr_dip * _noise(rng, n, 0.05),
        "Payload_PDCP_Total_GByte_TDD": ptdd,
        "Throughput_Cell_MAC_DL_Kbps_5G": np.where(mtn_5g, 230000 * _noise(rng, n, 0.08), np.nan),
        "Payload_RLC_Total_GBYTE_5G": np.where(mtn_5g, p5, np.nan),
    })
    for col in ("Throughput_UE_QCI9_DL_kbps_FDD", "Throughput_UE_QCI9_DL_kbps_TDD", "Throughput_HS_DC_NodeB_kbps_3G"):
        mtn[col] = _null_some(rng, mtn[col])
    mtn["Throughput_4G_kbs"] = mtn["Throughput_UE_QCI9_DL_kbps_FDD"]

    # -- MCI ------------------------------------------------------------------------------
    m5 = np.where(mci_5g, mci_total * (0.005 + 0.065 * g["f"]), np.nan)
    m3 = mci_total * (0.16 - 0.07 * g["f"])
    m2 = mci_total * (0.012 - 0.006 * g["f"])
    m4 = mci_total - m3 - m2 - np.nan_to_num(m5)
    mci_thr = _null_some(rng, pd.Series(14 * 1.12 ** g["t"] * speed_mci * thr_dip * _noise(rng, n, 0.05)))
    history = pd.DataFrame({
        "Date": g["d"], "NE": g["p"],
        "4G_Total_Data_Traffic_GB_Province": m4, "4G_User_Throughput_DL_Mbps_Province": mci_thr,
        "5G_Total_Data_Traffic_GB_Province": m5,
        "5G_Downlink_User_Throughput_Mbps_Province": np.where(mci_5g, 190 * _noise(rng, n, 0.08), np.nan),
        "3G_data_traffic_GB_Porv": m3, "2G_Payload_Total_Prov": m2,
    })
    mci_erl = 7.0e6 * g["share"] * 0.955 ** g["t"] * voice_day * _noise(rng, n, 0.03)

    # -- MTN vs MCI (MTN columns = MTN_DATA in other units, MCI = the history table) ------
    cmp = pd.DataFrame({
        "Date": g["d"], "Province": g["p"].map(SOURCE_SPELLING),
        "Total MTN Payload(PB)": mtn["Payload Total"] / 1e6,
        "MTN Mobile Payload(PB)": (mtn["Payload Total"] - mtn["Payload_PDCP_Total_GByte_TDD"]) / 1e6,
        "MTN Modem Payload(TB)": mtn["Payload_PDCP_Total_GByte_TDD"] / 1e3,
        "MCI Payload(PB)": (m2 + m3 + m4 + np.nan_to_num(m5)) / 1e6,
        "MTN Traffic (MErlang)": mtn["Erlang_Total"] / 1e6, "MCI Traffic (MErlang)": mci_erl / 1e6,
        "MTN Mobile Throughput(Mb/s)": mtn["Throughput_UE_QCI9_DL_kbps_FDD"] / 1e3,
        "MTN Modem Throughput(Mb/s)": mtn["Throughput_UE_QCI9_DL_kbps_TDD"] / 1e3,
        "MCI Throughput(Mb/s)": mci_thr,
    })

    # -- gaps a real collection has: two missing days, partial days ------------------------
    days = g["d"].drop_duplicates().sort_values().to_list()
    pick = rng.choice(len(days), 12, replace=False)
    missing, partial = [days[i] for i in pick[:2]], [days[i] for i in pick[2:]]
    keep = ~g["d"].isin(missing)
    for day in partial:
        gone = rng.choice(list(SHARE), 8 if day in partial[:5] else 2, replace=False)
        keep &= ~((g["d"] == day) & g["p"].isin(gone))
    mtn, cmp, history = mtn[keep], cmp[keep], history[keep]

    national = cmp.groupby("Date", as_index=False)[
        ["Total MTN Payload(PB)", "MTN Mobile Payload(PB)", "MTN Modem Payload(TB)", "MCI Payload(PB)",
         "MTN Traffic (MErlang)", "MCI Traffic (MErlang)"]
    ].sum(min_count=1)
    national["Province"] = "COUNTRY"  # national row has payload and Erlang, no throughput
    cmp = pd.concat([cmp, national], ignore_index=True)
    return mtn.reset_index(drop=True), cmp, history.reset_index(drop=True)


# -- SQL Server ---------------------------------------------------------------------------


def _write_history(pool, df: pd.DataFrame) -> None:
    def kind(c: str) -> str:
        return "date NOT NULL" if c == "Date" else "varchar(64) NOT NULL" if c == "NE" else "float NULL"

    cols = ",\n  ".join(f"[{c}] {kind(c)}" for c in df.columns)
    rows = [
        tuple(None if isinstance(v, float) and np.isnan(v) else (v.date() if isinstance(v, pd.Timestamp) else v)
              for v in row)
        for row in df.itertuples(index=False, name=None)
    ]
    with pool.connection() as conn:
        cur = conn.cursor()
        cur.execute(f"IF OBJECT_ID('dbo.{HISTORY}', 'U') IS NOT NULL DROP TABLE dbo.[{HISTORY}]")
        cur.execute(f"CREATE TABLE dbo.[{HISTORY}] (\n  {cols},\n  CONSTRAINT [pk_{HISTORY}] PRIMARY KEY ([Date], [NE])\n)")
        cur.fast_executemany = True
        cur.executemany(
            f"INSERT INTO dbo.[{HISTORY}] ({', '.join(f'[{c}]' for c in df.columns)}) "
            f"VALUES ({', '.join('?' * len(df.columns))})",
            rows,
        )
    print(f"dbo.{HISTORY}: {len(df)} rows written")


def write_demo_database(mtn: pd.DataFrame, cmp: pd.DataFrame, history: pd.DataFrame) -> str:
    from dotenv import load_dotenv

    from src.config.settings import DatabaseSettings
    from src.db.connection import DatabasePool

    load_dotenv(ROOT / ".env")
    db = DatabaseSettings()
    name = db.demo_name.strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise SystemExit(f"DEMO_DB_NAME must be a plain name (letters, digits, _), not {name!r}")
    if name.lower() == db.name.strip().lower():
        raise SystemExit("DEMO_DB_NAME equals DB_NAME: refusing to overwrite the real database")
    with DatabasePool(db.model_copy(update={"name": "master", "data_mode": "real"})).connection() as conn:
        conn.cursor().execute(f"IF DB_ID(N'{name}') IS NULL CREATE DATABASE [{name}]")
    pool = DatabasePool(db.model_copy(update={"data_mode": "demo"}))
    with pool.connection() as conn:
        conn.cursor().execute("IF SCHEMA_ID('telecom') IS NULL EXEC('CREATE SCHEMA telecom')")
    write_table(pool, MTN_TABLE, mtn, ["date", "province"])
    write_table(pool, CMP_TABLE, cmp, ["date", "province"])
    _write_history(pool, history)
    return name


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--end", default=str(date.today() - timedelta(days=1)), help="last day (YYYY-MM-DD)")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--dry-run", action="store_true", help="generate and report, write nothing")
    args = parser.parse_args()

    from src.semantic.telecom import DEMO_CATALOG, load_telecom_catalog

    info = {p["name"]: p for p in load_telecom_catalog(demo=False).provinces}
    raw_mtn, raw_cmp, history = build(date.fromisoformat(args.end), args.seed)
    mtn = clean_mtn(raw_mtn, info)
    cmp, merged = clean_compare(raw_cmp, info)
    for label, df in (("mtn_province_daily", mtn), ("operator_compare_daily", cmp)):
        flags = df["quality_flag"].dropna().str.split(",").explode().value_counts().to_dict()
        print(f"{label}: {len(df)} rows, {df['date'].min().date()}..{df['date'].max().date()}, flags {flags}")
    print(f"{HISTORY}: {len(history)} rows")
    last = cmp[(cmp["is_national"] == 1)].tail(30)
    print(f"last 30 days national: MTN {last['mtn_payload_total_pb'].mean():.2f} PB/day, "
          f"MCI {last['mci_payload_total_pb'].mean():.2f} PB/day")
    if args.dry_run:
        return
    name = write_demo_database(mtn, cmp, history)
    write_catalog(mtn, cmp, merged, out=DEMO_CATALOG, outage_day=OUTAGE,
                  generated_from=f"SYNTHETIC demo data by scripts/make_demo_data.py (seed {args.seed}); "
                                 "not real network data")
    print(f"done: database {name}. Set DATA_MODE=demo in .env and restart the backend.")


if __name__ == "__main__":
    main()
