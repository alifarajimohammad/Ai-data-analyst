"""Load the MTN Irancell / MCI operator workbook into SQL Server and write its semantic catalog.

    python scripts/load_operator_data.py                 # D:\\MTN.xlsx -> SQL Server + catalog
    python scripts/load_operator_data.py --excel other.xlsx --dry-run

Sheets
------
MTN_DATA   MTN Irancell, one row per province per day, every technology (2G/3G/4G FDD/4G TDD/5G).
MCIMTN_C   MTN Irancell vs MCI (Hamrah-e Aval), one row per province per day, plus a 'Country' row.

Verified relations (on the 2026-10 workbook)
--------------------------------------------
- Payload Total = 2G + 3G + 4G FDD + 4G TDD + 5G payload (GB); Erlang_Total = 2G + 3G + VoLTE (Erlang).
- Throughput_4G_kbs is identical to Throughput_UE_QCI9_DL_kbps_FDD (MTN mobile LTE user DL throughput).
- MCIMTN_C MTN columns are MTN_DATA in other units: Total PB = Payload Total/1e6, Modem TB = TDD GB/1e3,
  Mobile PB = (Total - TDD)/1e6, MErlang = Erlang_Total/1e6, Mobile/Modem Mb/s = FDD/TDD kbps/1e3.
- MCI values equal the MCI network already in this database (dbo.IRAN_PS_Province_Daily and the
  telecom.* vendor tables): MCI Payload = 2G+3G+4G+5G payload, MCI Throughput = 4G DL user throughput.

Output
------
telecom.mtn_province_daily        cleaned MTN_DATA
telecom.operator_compare_daily    cleaned MCIMTN_C (duplicates merged, 'Country' -> province 'Iran')
semantic/operator_catalog.yaml    tables, KPI definitions, coverage, profile, analysis notes
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CATALOG_OUT = ROOT / "semantic" / "operator_catalog.yaml"
MTN_TABLE = "mtn_province_daily"
CMP_TABLE = "operator_compare_daily"

# workbook spelling -> catalog province name (semantic/telecom_kpi_catalog.yaml geography)
PROVINCES = {
    "ALBORZ": "Alborz", "ARDEBIL": "Ardebil", "BUSHEHR": "Bushehr",
    "CHAHARMAHAL&BAKHTYARI": "Chahar Mahal Va Bakhtiari", "EAST AZARBAIJAN": "East Azarbaijan",
    "ESFEHAN": "Esfahan", "FARS": "Fars", "GILAN": "Gilan", "GOLESTAN": "Golestan", "HAMEDAN": "Hamedan",
    "HORMOZGAN": "Hormozgan", "ILAM": "Ilam", "KERMAN": "Kerman", "KERMANSHAH": "Kermanshah",
    "KHORASAN JONOBI": "South Khorasan", "KHORASAN RAZAVI": "Khorasan Razavi",
    "KHORASAN SHOMALI": "North Khorasan", "KHUZESTAN": "Khuzestan",
    "KOHGILUYEH&BOYER AHMAD": "Kohgiluyeh Va Boyer Ahmad", "KORDESTAN": "Kordestan", "LORESTAN": "Lorestan",
    "MARKAZI": "Markazi", "MAZANDARAN": "Mazandaran", "QAZVIN": "Qazvin", "QOM": "Qom", "SEMNAN": "Semnan",
    "SISTAN&BALOCHESTAN": "Sistan Va Baluchestan", "TEHRAN": "Tehran", "WEST AZARBAIJAN": "West Azarbaijan",
    "YAZD": "Yazd", "ZANJAN": "Zanjan",
    "COUNTRY": "Iran", "UNKNOWN": "Unknown",
}

MTN_COLUMNS = {
    "time": "date", "element": "province_source",
    "Erlang_Total": "cs_traffic_total_erl", "Payload Total": "payload_total_gb",
    "Throughput_4G_kbs": "_thr_4g_duplicate",
    "Erlang_2G": "cs_traffic_2g_erl", "PAYLOAD_TOTAL_GBYTE_2G": "payload_2g_gb", "Throughput_2G": "dl_thr_2g_kbps",
    "Payload_Total_GByte_3G": "payload_3g_gb", "Erlang_3G": "cs_traffic_3g_erl",
    "Throughput_HS_DC_NodeB_kbps_3G": "dl_thr_3g_hsdpa_kbps",
    "Erlang_VoLTE": "volte_traffic_erl",
    "Throughput_UE_QCI9_DL_kbps_FDD": "dl_user_thr_4g_fdd_kbps", "Payload_PDCP_Total_Gbyte_FDD": "payload_4g_fdd_gb",
    "Throughput_UE_QCI9_DL_kbps_TDD": "dl_user_thr_4g_tdd_kbps", "Payload_PDCP_Total_GByte_TDD": "payload_4g_tdd_gb",
    "Throughput_Cell_MAC_DL_Kbps_5G": "dl_cell_mac_thr_5g_kbps", "Payload_RLC_Total_GBYTE_5G": "payload_5g_gb",
}
CMP_COLUMNS = {
    "Date": "date", "Province": "province_source",
    "Total MTN Payload(PB)": "mtn_payload_total_pb", "MTN Mobile Payload(PB)": "mtn_mobile_payload_pb",
    "MTN Modem Payload(TB)": "mtn_modem_payload_tb", "MCI Payload(PB)": "mci_payload_total_pb",
    "MTN Traffic (MErlang)": "mtn_cs_traffic_merl", "MCI Traffic (MErlang)": "mci_cs_traffic_merl",
    "MTN Mobile Throughput(Mb/s)": "mtn_mobile_dl_thr_mbps", "MTN Modem Throughput(Mb/s)": "mtn_modem_dl_thr_mbps",
    "MCI Throughput(Mb/s)": "mci_dl_thr_mbps",
}

OPERATOR_ALIASES = ("operator", "operators", "اپراتور", "اپراتورها", "competitor", "رقیب", "رقبا",
                    "comparison", "compare", "vs", "مقایسه", "benchmark", "بنچمارک", "market", "بازار")
MTN_ALIASES = ("mtn", "irancell", "mtn irancell", "ایرانسل", "ایران سل", "ام تی ان")
MCI_ALIASES = ("mci", "hamrah", "hamrah aval", "hamrahe aval", "همراه اول", "همراه", "همراه‌اول", "ام سی آی")

# column -> (description, family, unit, aggregation, better_when, weight, extra aliases, valid_range)
MTN_METRICS = {
    "cs_traffic_total_erl": ("MTN Irancell total circuit-switched voice traffic = 2G + 3G + VoLTE (daily Erlang).",
                             "traffic_volume", "erlang", "sum", "context_dependent", "",
                             ("cs traffic", "voice traffic", "total erlang", "ترافیک صوتی", "ترافیک cs", "ارلنگ کل"), None),
    "cs_traffic_2g_erl": ("MTN Irancell 2G (GSM) voice traffic, Erlang.", "traffic_volume", "erlang", "sum",
                          "context_dependent", "", ("2g voice", "gsm erlang", "ارلنگ 2g"), None),
    "cs_traffic_3g_erl": ("MTN Irancell 3G (UMTS) CS voice traffic, Erlang.", "traffic_volume", "erlang", "sum",
                          "context_dependent", "", ("3g voice", "umts erlang", "ارلنگ 3g"), None),
    "volte_traffic_erl": ("MTN Irancell VoLTE (4G voice, QCI1) traffic, Erlang.", "traffic_volume", "erlang", "sum",
                          "context_dependent", "", ("volte", "ولت", "4g voice", "ارلنگ volte"), None),
    "payload_total_gb": ("MTN Irancell total data payload = 2G + 3G + 4G FDD + 4G TDD + 5G, GB.", "traffic_volume",
                         "GB", "sum", "context_dependent", "",
                         ("payload total", "total payload", "data traffic", "پیلود کل", "ترافیک دیتا", "ps traffic"), None),
    "payload_2g_gb": ("MTN Irancell 2G (GPRS/EDGE) payload, GB.", "traffic_volume", "GB", "sum", "context_dependent", "",
                      ("2g payload", "پیلود 2g"), (0.0, 5000.0)),
    "payload_3g_gb": ("MTN Irancell 3G (HSPA) payload, GB.", "traffic_volume", "GB", "sum", "context_dependent", "",
                      ("3g payload", "پیلود 3g"), None),
    "payload_4g_fdd_gb": ("MTN Irancell 4G FDD (mobile phones) PDCP payload, GB. 'MTN Mobile' payload.",
                          "traffic_volume", "GB", "sum", "context_dependent", "",
                          ("4g payload", "lte payload", "fdd payload", "mobile payload", "پیلود 4g", "پیلود موبایل"), None),
    "payload_4g_tdd_gb": ("MTN Irancell 4G TDD (fixed-wireless modems / TD-LTE) PDCP payload, GB. 'MTN Modem' payload.",
                          "traffic_volume", "GB", "sum", "context_dependent", "",
                          ("tdd payload", "modem payload", "td-lte", "پیلود مودم", "پیلود tdd"), None),
    "payload_4g_gb": ("MTN Irancell total 4G payload = FDD + TDD, GB (computed at load).", "traffic_volume", "GB",
                      "sum", "context_dependent", "", ("payload 4g", "4g traffic", "ترافیک 4g", "پیلود کل 4g"), None),
    "payload_5g_gb": ("MTN Irancell 5G NR (RLC) payload, GB.", "traffic_volume", "GB", "sum", "context_dependent", "",
                      ("5g payload", "nr payload", "پیلود 5g"), None),
    "dl_user_thr_4g_fdd_kbps": ("MTN Irancell 4G FDD average DL user throughput (UE, QCI9), kbps. Same as "
                                "'Throughput_4G_kbs' and 'MTN Mobile Throughput'. Divide by 1000 for Mbps.",
                                "user_throughput", "kbps", "weighted_average_preferred", "higher", "payload_4g_fdd_gb",
                                ("4g throughput", "lte throughput", "mobile throughput", "download speed", "سرعت 4g",
                                 "تروپوت 4g", "سرعت دانلود"), None),
    "dl_user_thr_4g_tdd_kbps": ("MTN Irancell 4G TDD average DL user throughput (QCI9), kbps = 'MTN Modem Throughput'.",
                                "user_throughput", "kbps", "weighted_average_preferred", "higher", "payload_4g_tdd_gb",
                                ("tdd throughput", "modem throughput", "سرعت مودم", "تروپوت tdd"), None),
    "dl_thr_2g_kbps": ("MTN Irancell 2G (EDGE) DL throughput, kbps.", "user_throughput", "kbps",
                       "weighted_average_preferred", "higher", "payload_2g_gb", ("2g throughput", "edge throughput"), None),
    "dl_thr_3g_hsdpa_kbps": ("MTN Irancell 3G HSDPA (incl. DC) DL throughput per NodeB, kbps.", "user_throughput",
                             "kbps", "weighted_average_preferred", "higher", "payload_3g_gb",
                             ("3g throughput", "hsdpa throughput", "سرعت 3g"), None),
    "dl_cell_mac_thr_5g_kbps": ("MTN Irancell 5G cell MAC DL throughput (cell level, not per user), kbps.",
                                "cell_throughput", "kbps", "weighted_average_preferred", "higher", "payload_5g_gb",
                                ("5g throughput", "nr throughput", "سرعت 5g", "تروپوت 5g"), None),
}
CMP_METRICS = {
    "mtn_payload_total_pb": ("MTN Irancell total data payload (all technologies, incl. TDD modems), PB "
                             "(1 PB = 1,000,000 GB).", "traffic_volume", "PB", "sum", "context_dependent", "",
                             MTN_ALIASES + ("payload", "total payload", "پیلود", "ترافیک دیتا"), None),
    "mtn_mobile_payload_pb": ("MTN Irancell payload without TDD modems (= total - TDD), PB.", "traffic_volume", "PB",
                              "sum", "context_dependent", "", MTN_ALIASES + ("mobile payload", "پیلود موبایل"), None),
    "mtn_modem_payload_tb": ("MTN Irancell 4G TDD (modem / TD-LTE) payload, TB (1 TB = 1,000 GB). No MCI equivalent.",
                             "traffic_volume", "TB", "sum", "context_dependent", "",
                             MTN_ALIASES + ("modem payload", "tdd", "پیلود مودم"), None),
    "mci_payload_total_pb": ("MCI (Hamrah-e Aval) total data payload, all technologies (2G+3G+4G+5G), PB.",
                             "traffic_volume", "PB", "sum", "context_dependent", "",
                             MCI_ALIASES + ("payload", "total payload", "پیلود", "ترافیک دیتا"), None),
    "mtn_cs_traffic_merl": ("MTN Irancell total CS voice traffic (2G+3G+VoLTE), million Erlang.", "traffic_volume",
                            "MErlang", "sum", "context_dependent", "",
                            MTN_ALIASES + ("cs traffic", "voice", "erlang", "ترافیک صوتی", "ارلنگ"), None),
    "mci_cs_traffic_merl": ("MCI total CS voice traffic, million Erlang.", "traffic_volume", "MErlang", "sum",
                            "context_dependent", "", MCI_ALIASES + ("cs traffic", "voice", "erlang", "ترافیک صوتی", "ارلنگ"),
                            None),
    "mtn_mobile_dl_thr_mbps": ("MTN Irancell 4G FDD (mobile) average DL user throughput, Mb/s. Compare with "
                               "mci_dl_thr_mbps.", "user_throughput", "Mbps", "weighted_average_preferred", "higher",
                               "mtn_mobile_payload_pb",
                               MTN_ALIASES + ("throughput", "lte throughput", "download speed", "سرعت", "تروپوت"), None),
    "mtn_modem_dl_thr_mbps": ("MTN Irancell 4G TDD (modem) average DL user throughput, Mb/s. No MCI equivalent.",
                              "user_throughput", "Mbps", "weighted_average_preferred", "higher", "mtn_modem_payload_tb",
                              MTN_ALIASES + ("modem throughput", "tdd throughput", "سرعت مودم"), None),
    "mci_dl_thr_mbps": ("MCI 4G (LTE) average DL user throughput, Mb/s. MCI reports ONE LTE throughput (no FDD/TDD or "
                        "mobile/modem split); it equals 4G_User_Throughput_DL_Mbps_Province in dbo.IRAN_PS_Province_Daily.",
                        "user_throughput", "Mbps", "weighted_average_preferred", "higher", "mci_payload_total_pb",
                        MCI_ALIASES + ("throughput", "lte throughput", "download speed", "سرعت", "تروپوت"), None),
}

MTN_NOTES = [
    "OPERATOR: MTN Irancell only. Everything else in this database (telecom.* vendor tables and "
    "dbo.IRAN_PS_Province_Daily) is the MCI network.",
    "Grain: one row per province per day (2024-07-23 onward). Use it for MTN technology mix, trends and history.",
    "payload_total_gb = payload_2g_gb + payload_3g_gb + payload_4g_fdd_gb + payload_4g_tdd_gb + payload_5g_gb; "
    "cs_traffic_total_erl = cs_traffic_2g_erl + cs_traffic_3g_erl + volte_traffic_erl (verified exactly).",
    "4G FDD = mobile phones, 4G TDD = fixed-wireless modems (TD-LTE). 'MTN 4G throughput' means "
    "dl_user_thr_4g_fdd_kbps unless the user says TDD/modem.",
    "Throughputs are kbps; divide by 1000 for Mbps. Never SUM or simple-average throughput across provinces "
    "or days: SUM(thr*w)/NULLIF(SUM(CASE WHEN thr IS NOT NULL THEN w END),0) with the payload of the same "
    "technology as weight w (rows with NULL throughput must not count in the weight).",
    "Technology share = 100*SUM(tech payload)/NULLIF(SUM(payload_total_gb),0); VoLTE share of voice = "
    "100*SUM(volte_traffic_erl)/NULLIF(SUM(cs_traffic_total_erl),0). Aggregate first, then divide.",
    "National MTN totals: SUM over provinces excluding province 'Unknown' (150 small unmapped rows) unless asked.",
    "quality_flag (NULL = clean): partial_day (fewer than 25 provinces reported), unknown_province, "
    "payload_2g_glitch (counter error), low_outlier/high_outlier (below 0.35x / above 3x the province's 15-day "
    "median: partial collection or a real event such as a nationwide outage, e.g. 2026-01-09). Use "
    "quality_flag IS NULL for rankings, averages and normal-day trends and say how many rows were excluded; "
    "keep flagged days when the user asks about that date or about outages.",
]
CMP_NOTES = [
    "OPERATOR COMPARISON: MTN Irancell (columns mtn_*) vs MCI / Hamrah-e Aval (columns mci_*), one row per "
    "province per day; province 'Iran' (is_national = 1) is the operator's national total.",
    "National values: use the is_national = 1 row for payload and Erlang. It has NO throughput: national "
    "throughput = payload-weighted average of the provinces (is_national = 0).",
    "Weighted throughput over provinces or days: SUM(thr*w)/NULLIF(SUM(CASE WHEN thr IS NOT NULL THEN w END),0); "
    "w = mtn_mobile_payload_pb for mtn_mobile_dl_thr_mbps, mtn_modem_payload_tb for mtn_modem_dl_thr_mbps, "
    "mci_payload_total_pb for mci_dl_thr_mbps. ~3.5% of rows have NULL throughput: never count their weight.",
    "Never add the is_national row to province rows. Province rankings use is_national = 0.",
    "Like-for-like: total payload mtn_payload_total_pb vs mci_payload_total_pb; voice mtn_cs_traffic_merl vs "
    "mci_cs_traffic_merl; throughput mtn_mobile_dl_thr_mbps vs mci_dl_thr_mbps (both LTE DL user throughput; MCI "
    "has no technology or mobile/modem split). MTN modem (TDD) payload/throughput have no MCI equivalent.",
    "Units: PB = 1,000,000 GB, TB = 1,000 GB, MErlang = 1,000,000 Erlang. mtn_modem_payload_tb is TB, the "
    "other payloads PB: divide TB by 1000 before mixing with PB.",
    "Share of the two-operator market = 100*SUM(mtn)/NULLIF(SUM(mtn)+SUM(mci),0); ratio MTN/MCI = "
    "SUM(mtn)/NULLIF(SUM(mci),0). Aggregate to the requested period/region first, then divide.",
    "Leader per province: compare the two columns of the same row/period; difference = mtn - mci "
    "(compute in SQL).",
    "Charts: MTN Irancell = yellow, MCI = blue (applied automatically to mtn_*/mci_* columns).",
    "quality_flag (NULL = clean): partial_day (province missing that day), mtn_/mci_low_outlier and "
    "mtn_/mci_high_outlier (below 0.35x / above 3x the province's 15-day median: partial collection or a real "
    "event, e.g. 2026-01-09 when both operators dropped in all provinces). Use quality_flag IS NULL for "
    "rankings, averages and normal-day trends and say how many rows were excluded; keep flagged days when the "
    "user asks about that date or about outages.",
    "Cross-check: MCI values equal the MCI tables (mci_payload_total_pb ~ (2G+3G+4G+5G GB in "
    "dbo.IRAN_PS_Province_Daily)/1e6; mci_dl_thr_mbps = its 4G_User_Throughput_DL_Mbps_Province).",
]


def province_info() -> dict[str, dict]:
    from src.semantic.telecom import load_telecom_catalog

    return {p["name"]: p for p in load_telecom_catalog(demo=False).provinces}


def _map_provinces(df: pd.DataFrame, info: dict[str, dict]) -> pd.DataFrame:
    raw = df["province_source"].astype(str).str.strip()
    df["province"] = raw.str.upper().map(PROVINCES)
    missing = sorted(raw[df["province"].isna()].unique())
    if missing:
        raise SystemExit(f"Unmapped province spellings, add them to PROVINCES: {missing}")
    df["province_fa"] = df["province"].map(lambda p: info.get(p, {}).get("name_fa") or {"Iran": "کل کشور", "Unknown": "نامشخص"}.get(p, ""))
    df["province_code"] = df["province"].map(lambda p: (info.get(p, {}).get("codes") or [""])[0])
    return df


def _outliers(df: pd.DataFrame, column: str, low: float = 0.35, high: float = 3.0) -> tuple[pd.Series, pd.Series]:
    """Values far from the province's centred 15-day rolling median (partial collections, glitches)."""
    ordered = df.sort_values(["province", "date"])
    med = ordered.groupby("province")[column].transform(lambda s: s.rolling(15, center=True, min_periods=5).median())
    ratio = (ordered[column] / med.replace(0, np.nan)).reindex(df.index)
    return ratio < low, ratio > high


def _flag(df: pd.DataFrame, mask: pd.Series, label: str) -> None:
    mask = mask.astype("boolean").fillna(False).astype(bool)
    df.loc[mask, "quality_flag"] = df.loc[mask, "quality_flag"].fillna("").map(lambda f: f"{f},{label}".strip(","))


def clean_mtn(raw: pd.DataFrame, info: dict[str, dict]) -> pd.DataFrame:
    df = raw.rename(columns=MTN_COLUMNS)
    unknown = [c for c in raw.columns if c not in MTN_COLUMNS]
    if unknown:
        raise SystemExit(f"MTN_DATA has new columns, define them first: {unknown}")
    df = df.drop(columns=["_thr_4g_duplicate"])
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    df = _map_provinces(df, info)
    df["payload_4g_gb"] = df[["payload_4g_fdd_gb", "payload_4g_tdd_gb"]].sum(axis=1, min_count=1)
    df["quality_flag"] = None
    counts = df[df.province != "Unknown"].groupby("date")["province"].nunique()
    _flag(df, df["date"].isin(counts[counts < 25].index), "partial_day")
    _flag(df, df["province"] == "Unknown", "unknown_province")
    med2g = df.groupby("province")["payload_2g_gb"].transform("median")
    _flag(df, df["payload_2g_gb"] > np.maximum(50 * med2g, 1000), "payload_2g_glitch")
    real = df["province"] != "Unknown"
    for col in ("payload_total_gb", "cs_traffic_total_erl"):
        low, high = _outliers(df[real], col)
        _flag(df, low.reindex(df.index), "low_outlier")
        _flag(df, high.reindex(df.index), "high_outlier")
    df["quality_flag"] = df["quality_flag"].map(lambda f: ",".join(dict.fromkeys(f.split(","))) if isinstance(f, str) else None)
    order = ["date", "province", "province_fa", "province_code", "province_source", *MTN_METRICS, "quality_flag"]
    return df[order].sort_values(["date", "province"]).reset_index(drop=True)


def clean_compare(raw: pd.DataFrame, info: dict[str, dict]) -> tuple[pd.DataFrame, int]:
    df = raw.rename(columns=CMP_COLUMNS)
    unknown = [c for c in raw.columns if c not in CMP_COLUMNS]
    if unknown:
        raise SystemExit(f"MCIMTN_C has new columns, define them first: {unknown}")
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    before = len(df)
    # duplicates are identical or differ only by a missing throughput: keep the first non-null value
    df = df.groupby(["date", "province_source"], as_index=False, sort=False).first()
    merged = before - len(df)
    df = _map_provinces(df, info)
    df["is_national"] = (df["province"] == "Iran").astype(int)
    df["quality_flag"] = None
    prov = df["is_national"] == 0
    counts = df[prov].groupby("date")["province"].nunique()
    _flag(df, df["date"].isin(counts[counts < 31].index) & prov, "partial_day")
    for col, op in (("mtn_payload_total_pb", "mtn"), ("mci_payload_total_pb", "mci"),
                    ("mtn_cs_traffic_merl", "mtn"), ("mci_cs_traffic_merl", "mci")):
        low, high = _outliers(df[prov], col)
        _flag(df, low.reindex(df.index), f"{op}_low_outlier")
        _flag(df, high.reindex(df.index), f"{op}_high_outlier")
    df["quality_flag"] = df["quality_flag"].map(lambda f: ",".join(dict.fromkeys(f.split(","))) if isinstance(f, str) else None)
    order = ["date", "province", "province_fa", "province_code", "province_source", "is_national", *CMP_METRICS, "quality_flag"]
    return df[order].sort_values(["date", "is_national", "province"]).reset_index(drop=True), merged


# -- SQL Server -------------------------------------------------------------------------


def _sql_type(column: str) -> str:
    if column == "date":
        return "date NOT NULL"
    if column == "is_national":
        return "bit NOT NULL"
    if column in ("province", "province_source", "province_code"):
        return "varchar(64) NOT NULL" if column == "province" else "varchar(64) NULL"
    if column == "province_fa":
        return "nvarchar(64) NULL"
    if column == "quality_flag":
        return "varchar(128) NULL"
    return "float NULL"


def write_table(pool, table: str, df: pd.DataFrame, key: list[str]) -> None:
    cols = ",\n  ".join(f"[{c}] {_sql_type(c)}" for c in df.columns)
    with pool.connection() as conn:
        cur = conn.cursor()
        cur.execute(f"IF OBJECT_ID('telecom.{table}', 'U') IS NOT NULL DROP TABLE telecom.[{table}]")
        cur.execute(f"CREATE TABLE telecom.[{table}] (\n  {cols},\n  CONSTRAINT [pk_{table}] PRIMARY KEY ({', '.join(f'[{k}]' for k in key)})\n)")
        cur.fast_executemany = True
        rows = [
            tuple(None if (isinstance(v, float) and np.isnan(v)) or v is pd.NaT else (v.date() if isinstance(v, pd.Timestamp) else v)
                  for v in row)
            for row in df.itertuples(index=False, name=None)
        ]
        cur.executemany(
            f"INSERT INTO telecom.[{table}] ({', '.join(f'[{c}]' for c in df.columns)}) VALUES ({', '.join('?' * len(df.columns))})",
            rows,
        )
        cur.execute(f"CREATE INDEX [ix_{table}_province] ON telecom.[{table}] ([province], [date])")
    print(f"telecom.{table}: {len(df)} rows written")


# -- semantic catalog ---------------------------------------------------------------------


def _profile(series: pd.Series) -> dict:
    s = series.dropna()
    if s.empty:
        return {"non_null_rows": 0}
    return {"non_null_rows": int(len(s)), "min": round(float(s.min()), 4), "max": round(float(s.max()), 4),
            "mean": round(float(s.mean()), 4)}


def _table_entry(table: str, df: pd.DataFrame, metrics: dict, description: str, notes: list[str],
                 operator: str, extra_dims: list[dict]) -> dict:
    days = sorted(df["date"].dt.date.unique())
    dims = [
        {"name": "date", "physical_column": "date", "source_column": "time/Date", "semantic_role": "time",
         "description": "Day (date, no time part)."},
        {"name": "province", "physical_column": "province", "source_column": "element/Province", "semantic_role": "province",
         "description": "Province, catalog English spelling (Tehran, Esfahan, Khorasan Razavi, South Khorasan, ...)."},
        {"name": "province_fa", "physical_column": "province_fa", "source_column": "-", "semantic_role": "province_name_fa",
         "description": "Persian province name."},
        {"name": "province_code", "physical_column": "province_code", "source_column": "-", "semantic_role": "province_code",
         "description": "Two-letter province code (TH, ES, KH, ...)."},
        {"name": "province_source", "physical_column": "province_source", "source_column": "element/Province",
         "semantic_role": "province_source_spelling",
         "description": "Spelling in the workbook (ESFEHAN, KHORASAN JONOBI, SISTAN&BALOCHESTAN, Country, unknown)."},
        *extra_dims,
        {"name": "quality_flag", "physical_column": "quality_flag", "source_column": "-", "semantic_role": "quality_flag",
         "description": "NULL when clean; comma-separated data quality flags otherwise."},
    ]
    return {
        "id": table,
        "database_schema": "telecom",
        "database_table": table,
        "physical_table": f"telecom.{table}",
        "source": {"workbook": "MTN.xlsx"},
        "description": description,
        "technology": "multi_technology",
        "domain": "operator_benchmark",
        "vendor": "multi_vendor",
        "operator": operator,
        "entity_grain": "province",
        "time_grain": "day",
        "entity_key": ["province"],
        "analysis_notes": notes,
        "dimensions": dims,
        "metrics": [
            {"name": col, "physical_column": col, "source_column": src, "description": desc, "family": fam,
             "unit": unit, "default_aggregation": agg, "better_when": better, "weight_column": weight,
             "aliases": sorted(set(aliases) | {col.replace("_", " ")}
                               | (set(MTN_ALIASES) if operator == "MTN Irancell" else set())),
             "storage_type": "float",
             "quality_flags": [], "profile": _profile(df[col]),
             **({"valid_range": list(rng)} if rng else {})}
            for col, (desc, fam, unit, agg, better, weight, aliases, rng), src in (
                (c, metrics[c], next((k for k, v in {**MTN_COLUMNS, **CMP_COLUMNS}.items() if v == c), "computed"))
                for c in metrics
            )
        ],
        "coverage": {
            "date_from": str(days[0]), "date_to": str(days[-1]), "distinct_days": len(days),
            "row_count": int(len(df)), "province_values": sorted(df["province"].unique()),
            "missing_days": [str(d.date()) for d in pd.date_range(days[0], days[-1]).difference(pd.to_datetime(days))],
            "flagged_rows": int(df["quality_flag"].notna().sum()),
        },
    }


def write_catalog(
    mtn: pd.DataFrame,
    cmp: pd.DataFrame,
    merged: int,
    out: Path = CATALOG_OUT,
    generated_from: str = "MTN.xlsx (sheets MTN_DATA, MCIMTN_C) by scripts/load_operator_data.py",
    outage_day: str = "2026-01-09",
) -> None:
    """``out`` / ``generated_from`` / ``outage_day`` differ for the synthetic demo catalog (make_demo_data.py)."""
    mtn_notes = [n.replace("2026-01-09", outage_day) for n in MTN_NOTES]
    cmp_notes = [n.replace("2026-01-09", outage_day) for n in CMP_NOTES]
    catalog = {
        "catalog": {
            "name": "operator_comparison_catalog",
            "version": "1.0.0",
            "generated_from": generated_from,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "operators": {
                "MTN Irancell": {"aliases": list(MTN_ALIASES), "chart_color": "#F2C200"},
                "MCI": {"aliases": list(MCI_ALIASES), "chart_color": "#1F5AA6",
                        "note": "The rest of this database (telecom.* vendor tables, dbo.IRAN_PS_Province_Daily) is MCI."},
            },
            "duplicates_merged": merged,
        },
        "tables": [
            _table_entry(MTN_TABLE, mtn, MTN_METRICS,
                         "MTN Irancell daily KPIs per province for every technology (2G, 3G, 4G FDD, 4G TDD, 5G): "
                         "CS voice traffic (Erlang), data payload (GB) and DL throughput (kbps).",
                         mtn_notes, "MTN Irancell", []),
            _table_entry(CMP_TABLE, cmp, CMP_METRICS,
                         "Daily benchmark of MTN Irancell vs MCI per province and nationally: total payload (PB), "
                         "CS voice traffic (MErlang) and LTE DL user throughput (Mb/s).",
                         cmp_notes, "MTN Irancell vs MCI",
                         [{"name": "is_national", "physical_column": "is_national", "source_column": "Province='Country'",
                           "semantic_role": "national_flag",
                           "description": "1 = national total row (province 'Iran'), 0 = province row."}]),
        ],
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(catalog, allow_unicode=True, sort_keys=False, width=110), encoding="utf-8")
    print(f"catalog written: {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--excel", default=r"D:\MTN.xlsx")
    parser.add_argument("--dry-run", action="store_true", help="clean and report, write nothing")
    args = parser.parse_args()

    info = province_info()
    book = pd.ExcelFile(args.excel)
    mtn = clean_mtn(pd.read_excel(book, "MTN_DATA"), info)
    cmp, merged = clean_compare(pd.read_excel(book, "MCIMTN_C"), info)
    for name, df in (("MTN_DATA", mtn), ("MCIMTN_C", cmp)):
        flags = df["quality_flag"].dropna().str.split(",").explode().value_counts().to_dict()
        print(f"{name}: {len(df)} rows, {df['date'].min().date()}..{df['date'].max().date()}, flags {flags}")
    print(f"MCIMTN_C duplicates merged: {merged}")
    if args.dry_run:
        return

    from dotenv import load_dotenv

    from src.config.settings import Settings
    from src.db.connection import DatabasePool

    load_dotenv(ROOT / ".env")
    pool = DatabasePool(Settings().database)
    pool.open()
    write_table(pool, MTN_TABLE, mtn, ["date", "province"])
    write_table(pool, CMP_TABLE, cmp, ["date", "province"])
    write_catalog(mtn, cmp, merged)


if __name__ == "__main__":
    main()
