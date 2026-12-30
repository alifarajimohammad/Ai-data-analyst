"""KPI catalog: what the database contains and how users name it (English / Persian)."""

from __future__ import annotations

from dataclasses import dataclass

PROVINCE_TABLE = "IRAN_PS_Province_Daily"
HUAWEI_TABLE = "TH_H_LTE_Sec_Counter_Hourly"
ERICSSON_TABLE = "TH_E_LTE_Sec_Counter_Hourly"
SECTOR_TABLES = (HUAWEI_TABLE, ERICSSON_TABLE)


@dataclass(frozen=True)
class Kpi:
    key: str
    scope: str  # "province" | "sector"
    measure: str  # "traffic" | "throughput" | "prb" | "rrc"
    tech: str  # "2G" | "3G" | "4G" | "5G" | "ALL"
    alias: str  # result column name
    label_en: str
    label_fa: str
    unit: str
    expr: str  # province: per-row expression; sector: aggregate expression
    columns: tuple[str, ...]
    additive: bool  # True -> SUM over days/places, False -> AVG


_G2, _G3 = "[2G_Payload_Total_Prov]", "[3G_data_traffic_GB_Porv]"
_G4, _G5 = "[4G_Total_Data_Traffic_GB_Province]", "[5G_Total_Data_Traffic_GB_Province]"
_TOTAL_EXPR = (
    f"CASE WHEN COALESCE({_G2}, {_G3}, {_G4}, {_G5}) IS NULL THEN NULL "
    f"ELSE ISNULL({_G2}, 0) + ISNULL({_G3}, 0) + ISNULL({_G4}, 0) + ISNULL({_G5}, 0) END"
)
_TRAFFIC_COLS = (
    "2G_Payload_Total_Prov", "3G_data_traffic_GB_Porv",
    "4G_Total_Data_Traffic_GB_Province", "5G_Total_Data_Traffic_GB_Province",
)
_SHARE_DEN = f"NULLIF(SUM({_TOTAL_EXPR}), 0)"

KPIS: dict[str, Kpi] = {
    k.key: k
    for k in (
        # ---- Province daily table (all provinces) ----
        Kpi("traffic_2g", "province", "traffic", "2G", "Traffic_2G_GB", "2G Payload (GB)",
            "پیلود 2G (GB)", "GB", _G2, ("2G_Payload_Total_Prov",), True),
        Kpi("traffic_3g", "province", "traffic", "3G", "Traffic_3G_GB", "3G Data Traffic (GB)",
            "ترافیک دیتای 3G (GB)", "GB", _G3, ("3G_data_traffic_GB_Porv",), True),
        Kpi("traffic_4g", "province", "traffic", "4G", "Traffic_4G_GB", "4G Data Traffic (GB)",
            "ترافیک دیتای 4G (GB)", "GB", _G4, ("4G_Total_Data_Traffic_GB_Province",), True),
        Kpi("traffic_5g", "province", "traffic", "5G", "Traffic_5G_GB", "5G Data Traffic (GB)",
            "ترافیک دیتای 5G (GB)", "GB", _G5, ("5G_Total_Data_Traffic_GB_Province",), True),
        Kpi("traffic_total", "province", "traffic", "ALL", "Traffic_Total_GB",
            "Total Data Traffic 2G+3G+4G+5G (GB)", "کل ترافیک دیتا 2G+3G+4G+5G (GB)", "GB",
            _TOTAL_EXPR, _TRAFFIC_COLS, True),
        Kpi("share_2g", "province", "share", "2G", "Share_2G_Pct", "2G Traffic Share",
            "سهم ترافیک 2G", "%", f"100.0 * SUM({_G2}) / {_SHARE_DEN}", _TRAFFIC_COLS, False),
        Kpi("share_3g", "province", "share", "3G", "Share_3G_Pct", "3G Traffic Share",
            "سهم ترافیک 3G", "%", f"100.0 * SUM({_G3}) / {_SHARE_DEN}", _TRAFFIC_COLS, False),
        Kpi("share_4g", "province", "share", "4G", "Share_4G_Pct", "4G Traffic Share",
            "سهم ترافیک 4G", "%", f"100.0 * SUM({_G4}) / {_SHARE_DEN}", _TRAFFIC_COLS, False),
        Kpi("share_5g", "province", "share", "5G", "Share_5G_Pct", "5G Traffic Share",
            "سهم ترافیک 5G", "%", f"100.0 * SUM({_G5}) / {_SHARE_DEN}", _TRAFFIC_COLS, False),
        Kpi("thr_4g", "province", "throughput", "4G", "Thr_4G_Mbps", "4G DL User Throughput (Mbps)",
            "سرعت دانلود کاربر 4G (Mbps)", "Mbps", "[4G_User_Throughput_DL_Mbps_Province]",
            ("4G_User_Throughput_DL_Mbps_Province",), False),
        Kpi("thr_5g", "province", "throughput", "5G", "Thr_5G_Mbps", "5G DL User Throughput (Mbps)",
            "سرعت دانلود کاربر 5G (Mbps)", "Mbps", "[5G_Downlink_User_Throughput_Mbps_Province]",
            ("5G_Downlink_User_Throughput_Mbps_Province",), False),
        # ---- Sector hourly tables (Tehran LTE sectors, Huawei + Ericsson) ----
        Kpi("sec_payload", "sector", "traffic", "4G", "DL_Payload_GB", "LTE DL Payload (GB)",
            "پیلود دانلود LTE (GB)", "GB", "SUM(CAST(Total_DL_Payload_GB AS float))",
            ("Total_DL_Payload_GB",), True),
        Kpi("sec_thr", "sector", "throughput", "4G", "DL_Thr_Mbps",
            "LTE DL User Throughput, weighted (Mbps)", "توان دانلود LTE، وزنی (Mbps)", "Mbps",
            "SUM(CAST(THR_Num AS float)) / NULLIF(SUM(CAST(THR_Den AS float)), 0)",
            ("THR_Num", "THR_Den"), False),
        Kpi("sec_prb", "sector", "prb", "4G", "PRB_Util_Pct", "DL PRB Utilization (%)",
            "بهره‌وری PRB دانلود (%)", "%", "AVG(CAST(DL_PRB_Utilization_Rate AS float))",
            ("DL_PRB_Utilization_Rate",), False),
        Kpi("sec_rrc", "sector", "rrc", "4G", "RRC_Connected_User", "RRC Connected User (sum)",
            "کاربران متصل RRC (مجموع)", "", "SUM(CAST(RRC_Connected_User AS float))",
            ("RRC_Connected_User",), True),
    )
}

PROVINCE_TRAFFIC = {"2G": "traffic_2g", "3G": "traffic_3g", "4G": "traffic_4g", "5G": "traffic_5g"}
PROVINCE_SHARE = {"2G": "share_2g", "3G": "share_3g", "4G": "share_4g", "5G": "share_5g"}
PROVINCE_THROUGHPUT = {"4G": "thr_4g", "5G": "thr_5g"}
SECTOR_BY_MEASURE = {"traffic": "sec_payload", "throughput": "sec_thr", "prb": "sec_prb", "rrc": "sec_rrc"}

TRAFFIC_UNIT_TERMS: dict[str, tuple[str, ...]] = {
    "GB": ("gb", "gigabyte", "gigabytes", "گیگابایت"),
    "TB": ("tb", "terabyte", "terabytes", "ترابایت"),
    "PB": ("pb", "petabyte", "petabytes", "پتابایت"),
}
TRAFFIC_UNIT_FROM_GB = {"GB": 1.0, "TB": 1_000.0, "PB": 1_000_000.0}

# ---------------------------------------------------------------------------
# How users name things
# ---------------------------------------------------------------------------

MEASURE_TERMS: dict[str, tuple[str, ...]] = {
    "traffic": (
        "traffic", "payload", "pay load", "data", "volume", "gb", "gigabyte", "gigabytes",
        "tb", "terabyte", "terabytes", "pb", "petabyte", "petabytes",
        "گیگابایت", "ترابایت", "پتابایت",
        "ترافیک", "پیلود", "پی لود", "پیلوود", "پایلود", "دیتا", "داده", "حجم", "مصرف",
    ),
    "throughput": (
        "throughput", "thr", "thp", "thrput", "speed", "bitrate", "bit rate", "mbps", "data rate",
        "سرعت", "توان عملیاتی", "تروپوت", "ترو پوت", "ترپوت", "تروپت", "ثروپوت", "تراپوت",
        "تروپوتی", "توان دانلود",
    ),
    "prb": (
        "prb", "utilization", "utilisation", "پی آر بی", "بهره وری", "بهره برداری", "اشغال",
        "یوتیلیزیشن",
    ),
    "rrc": (
        "rrc", "connected user", "connected users", "users", "user", "subscribers",
        "آر آر سی", "کاربر", "کاربران", "یوزر", "مشترک", "مشترکین",
    ),
}
# "user" words only mean RRC when no throughput/speed word is present ("user throughput")
USER_WORDS = ("users", "user", "کاربر", "کاربران", "یوزر")

TECH_TERMS: dict[str, tuple[str, ...]] = {
    "2G": ("gsm", "edge", "gprs", "نسل دوم", "نسل 2", "تو جی", "توجی"),
    "3G": ("umts", "wcdma", "hspa", "نسل سوم", "نسل 3", "تری جی", "تریجی"),
    "4G": ("lte", "نسل چهارم", "نسل 4", "فور جی", "فورجی", "ال تی ای"),
    "5G": ("nr", "5gnr", "نسل پنجم", "نسل 5", "فایو جی", "فایوجی"),
}
BREAKDOWN_TERMS = (
    "all technologies", "all technology", "all techs", "all tech", "each technology",
    "per technology", "by technology", "every technology", "all levels", "all level",
    "all generations", "breakdown",
    "همه تکنولوژی", "همه تکنولوژی ها", "تمام تکنولوژی", "همه نسل", "همه نسل ها", "تمام نسل",
    "همه level", "همه لول", "همه سطوح", "هر تکنولوژی", "هر نسل", "به تفکیک تکنولوژی",
    "به تفکیک نسل", "تفکیک تکنولوژی", "تفکیک نسل",
)
SHARE_TERMS = (
    "share", "percentage", "percent", "ratio", "%",
    "سهم", "درصد", "نسبت",
)
# "Tehran relative to Yazd", "how many times" compare places; they do not ask for technology share
RELATIVE_TERMS = (
    "relative to", "compared to", "compared with", "times", "times more", "ratio of",
    "نسبت به", "چند برابر", "در مقایسه با", "برابر",
)
EXPLICIT_SHARE_TERMS = ("share", "percentage", "percent", "%", "سهم", "درصد")
PLACE_COMPARE_TERMS = (
    "compare", "comparison", "vs", "versus", "against", "compared to", "compared with",
    "relative to", "difference", "times",
    "مقایسه", "در مقابل", "در برابر", "نسبت به", "چند برابر", "تفاوت", "فرق", "اختلاف",
)


@dataclass(frozen=True)
class Concept:
    """A KPI family users ask about that may not exist in the database."""

    key: str
    label_en: str
    label_fa: str
    terms: tuple[str, ...]
    column_regex: str  # if no allowed column matches, the KPI does not exist


UNAVAILABLE_CONCEPTS: tuple[Concept, ...] = (
    Concept("erlang", "Erlang / voice traffic", "ترافیک صوتی (Erlang)",
            ("erlang", "erlangs", "erl", "voice", "speech", "cs traffic",
             "ارلنگ", "ارلانگ", "صوت", "صوتی", "صدا", "مکالمه"), r"erlang|voice"),
    Concept("volte", "VoLTE", "VoLTE",
            ("volte", "vo lte", "vo-lte", "qci1", "qci 1", "ims", "ولت", "وولت", "ولتی"),
            r"volte|qci1|ims"),
    Concept("vonr", "VoNR", "VoNR", ("vonr", "vo nr"), r"vonr"),
    Concept("drop", "Call / session drop rate", "نرخ قطع تماس (Drop)",
            ("drop rate", "call drop", "drop call", "dcr", "cdr", "erab drop",
             "دراپ", "قطع تماس", "قطعی تماس", "افت تماس"), r"drop"),
    Concept("cssr", "Call setup success / accessibility", "نرخ موفقیت برقراری تماس (CSSR)",
            ("cssr", "setup success", "accessibility", "call setup",
             "موفقیت برقراری", "برقراری تماس", "اکسسیبیلیتی"), r"setup_success|cssr|accessib"),
    Concept("availability", "Cell / site availability", "دسترس‌پذیری سایت/سلول",
            ("availability", "outage", "downtime", "دسترس پذیری", "دسترسپذیری", "در دسترس بودن",
             "قطعی سایت", "خاموشی"), r"avail|outage"),
    Concept("handover", "Handover", "هندآور (Handover)",
            ("handover", "hand over", "hosr", "هندآور", "هند اور", "هنداور", "هندوور"),
            r"handover|hosr"),
    Concept("latency", "Latency / delay", "تاخیر (Latency)",
            ("latency", "delay", "ping", "rtt", "jitter", "تاخیر", "لیتنسی", "پینگ", "جیتر"),
            r"latency|delay|rtt|jitter"),
    Concept("loss", "Packet loss", "Packet Loss",
            ("packet loss", "packet drop", "پکت لاس", "از دست رفتن بسته"), r"loss"),
    Concept("radio", "Radio quality (CQI / RSRP / RSRQ / SINR)", "کیفیت رادیویی (CQI/RSRP/RSRQ/SINR)",
            ("cqi", "rsrp", "rsrq", "sinr", "rssi", "coverage", "signal",
             "پوشش", "سیگنال", "آنتن دهی"), r"cqi|rsrp|rsrq|sinr|rssi"),
    Concept("uplink", "Uplink (UL) KPIs", "KPIهای آپلود (Uplink)",
            ("uplink", "upload", "ul", "آپلود", "اپلود", "آپ لینک", "آپلینک"),
            r"(^|_)ul(_|$)|uplink"),
    Concept("sms", "SMS", "پیامک (SMS)", ("sms", "پیامک", "اس ام اس"), r"sms"),
)

# ---------------------------------------------------------------------------
# Places
# ---------------------------------------------------------------------------

PROVINCE_ALIASES: dict[str, tuple[str, ...]] = {
    "Alborz": ("alborz", "karaj", "البرز", "کرج"),
    "Ardebil": ("ardebil", "ardabil", "اردبیل"),
    "Bushehr": ("bushehr", "بوشهر"),
    "Chahar Mahal Va Bakhtiari": (
        "chahar mahal va bakhtiari", "chaharmahal", "chahar mahal", "bakhtiari", "shahrekord",
        "چهارمحال و بختیاری", "چهار محال و بختیاری", "چهارمحال", "چهار محال", "بختیاری", "شهرکرد",
    ),
    "East Azarbaijan": (
        "east azarbaijan", "east azerbaijan", "tabriz", "آذربایجان شرقی", "اذربایجان شرقی", "تبریز",
    ),
    "Esfahan": ("esfahan", "isfahan", "esfehan", "اصفهان"),
    "Fars": ("fars", "shiraz", "فارس", "شیراز"),
    "Gilan": ("gilan", "guilan", "rasht", "گیلان", "رشت"),
    "Golestan": ("golestan", "gorgan", "گلستان", "گرگان"),
    "Hamedan": ("hamedan", "hamadan", "همدان"),
    "Hormozgan": ("hormozgan", "bandar abbas", "هرمزگان", "بندرعباس", "بندر عباس"),
    "Ilam": ("ilam", "ایلام"),
    "Kerman": ("kerman", "کرمان"),
    "Kermanshah": ("kermanshah", "کرمانشاه"),
    "Khorasan Razavi": (
        "khorasan razavi", "razavi khorasan", "razavi", "mashhad", "خراسان رضوی", "رضوی", "مشهد",
    ),
    "Khuzestan": ("khuzestan", "khouzestan", "ahvaz", "ahwaz", "خوزستان", "اهواز"),
    "Kohgiluyeh Va Boyer Ahmad": (
        "kohgiluyeh va boyer ahmad", "kohgiluyeh", "boyer ahmad", "yasuj",
        "کهگیلویه و بویراحمد", "کهگیلویه و بویر احمد", "کهگیلویه", "کهکیلویه", "بویراحمد",
        "بویر احمد", "یاسوج",
    ),
    "Kordestan": ("kordestan", "kurdistan", "sanandaj", "کردستان", "سنندج"),
    "Lorestan": ("lorestan", "khorramabad", "لرستان", "خرم آباد", "خرم اباد"),
    "Markazi": ("markazi", "arak", "مرکزی", "اراک"),
    "Mazandaran": ("mazandaran", "sari", "مازندران", "ساری"),
    "North Khorasan": ("north khorasan", "bojnurd", "bojnourd", "خراسان شمالی", "بجنورد"),
    "Qazvin": ("qazvin", "ghazvin", "قزوین"),
    "Qom": ("qom", "ghom", "قم"),
    "Semnan": ("semnan", "سمنان"),
    "Sistan Va Baluchestan": (
        "sistan va baluchestan", "sistan and baluchestan", "sistan", "baluchestan", "zahedan",
        "سیستان و بلوچستان", "سیستان", "بلوچستان", "زاهدان",
    ),
    "South Khorasan": ("south khorasan", "birjand", "خراسان جنوبی", "بیرجند"),
    "Tehran": ("tehran", "تهران"),
    "West Azarbaijan": (
        "west azarbaijan", "west azerbaijan", "urmia", "orumieh", "آذربایجان غربی",
        "اذربایجان غربی", "ارومیه",
    ),
    "Yazd": ("yazd", "یزد"),
    "Zanjan": ("zanjan", "زنجان"),
}
AMBIGUOUS_PLACES: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("khorasan", "خراسان"), ("Khorasan Razavi", "North Khorasan", "South Khorasan")),
    (("azarbaijan", "azerbaijan", "آذربایجان", "اذربایجان"), ("East Azarbaijan", "West Azarbaijan")),
)
PROVINCE_FA = {name: next(a for a in aliases if any("\u0600" <= c <= "\u06ff" for c in a))
               for name, aliases in PROVINCE_ALIASES.items()}

NATIONAL_TERMS = (
    "iran", "country", "national", "nationwide", "whole country", "all of iran",
    "ایران", "کشور", "کل کشور", "سراسر کشور", "سراسری", "کشوری",
)
BY_PROVINCE_TERMS = (
    "provinces", "each province", "per province", "by province", "all provinces", "province wise",
    "استان ها", "استانها", "همه استان", "تمام استان", "هر استان", "به تفکیک استان", "استان به استان",
)
# Ranking every province: these never inherit the previous turn's places
RANK_ALL_TERMS = (
    "rank", "ranking", "rank provinces", "رتبه بندی", "رتبه‌بندی", "رتبه بندی استان", "رنکینگ",
)
WHICH_PROVINCE_TERMS = (
    "which province", "what province", "کدام استان", "کدوم استان", "چه استانی", "کدام یک از استان",
)

# ---------------------------------------------------------------------------
# Sector / vendor
# ---------------------------------------------------------------------------

SECTOR_TERMS = (
    "sector", "sectors", "cell", "cells", "site", "sites", "vendor", "vendors",
    "سکتور", "سکتورها", "سلول", "سلولها", "سایت", "سایتها", "وندور", "سازنده",
)
VENDOR_TERMS: dict[str, tuple[str, ...]] = {
    "Huawei": ("huawei", "هواوی", "هوآوی", "هوواوی"),
    "Ericsson": ("ericsson", "ericson", "اریکسون", "اریکسن", "اریکسان"),
}
VENDOR_COMPARE_TERMS = ("vendor", "vendors", "vs", "versus", "compare", "وندور", "مقایسه", "در مقابل")
SECTOR_RANK_TERMS = (
    "which sector", "which cell", "which site",
    "کدام سکتور", "کدوم سکتور", "کدام سلول", "کدوم سلول", "کدام سایت", "کدوم سایت",
    "by sector", "per sector", "each sector", "به تفکیک سکتور", "سکتور به سکتور",
    "high traffic", "highest traffic", "busiest", "most traffic", "top sector", "top sectors",
    "پر ترافیک", "پرترافیک", "پرتردد", "شلوغ",
    "اسم سکتور", "نام سکتور", "اسامی سکتور", "سکتور برتر",
)
COUNT_TERMS = (
    "how many", "number of", "count", "total number",
    "چند", "چنتا", "چندتا", "تعداد", "شمار", "چه تعداد",
)

# ---------------------------------------------------------------------------
# Question shape
# ---------------------------------------------------------------------------

AGG_TERMS: dict[str, tuple[str, ...]] = {
    "max": (
        "max", "maximum", "highest", "peak", "most", "largest", "biggest", "greatest",
        "بیشترین", "بیشینه", "حداکثر", "ماکزیمم", "ماکسیمم", "ماکس", "پیک", "بالاترین", "اوج",
    ),
    "min": (
        "min", "minimum", "lowest", "least", "smallest",
        "کمترین", "کمینه", "حداقل", "مینیمم", "پایین ترین", "پایینترین",
        "least loaded", "lowest traffic", "کم ترافیک", "کم ترافیک ترین", "کمترافیک",
    ),
    "avg": ("avg", "average", "mean", "میانگین", "متوسط", "معدل"),
    "sum": (
        "sum", "total", "overall", "cumulative", "aggregate",
        "مجموع", "جمع", "کل", "کلی", "مجموعا", "تجمعی", "جمعا",
    ),
    "latest": (
        "latest", "last day", "most recent", "current", "today", "now",
        "آخرین روز", "آخرین مقدار", "آخرین داده", "آخرین تاریخ", "امروز", "الان", "فعلی",
    ),
}
SERIES_TERMS = ("daily", "per day", "each day", "by day", "day by day", "روزانه", "روز به روز", "هر روز")
HOURLY_TERMS = ("hourly", "per hour", "by hour", "each hour", "ساعتی", "ساعت به ساعت", "هر ساعت")
CHART_TERMS = (
    "chart", "plot", "graph", "draw", "visualize", "visualise", "diagram", "trend",
    "نمودار", "نمدار", "نموادر", "چارت", "گراف", "رسم", "ترسیم", "پلات", "روند",
)
TREND_TERMS = ("trend", "روند")
FOLLOW_UP_TERMS = (
    "it", "its", "that", "this", "same", "previous", "above", "also", "too",
    "what about", "how about", "and for", "and in",
    "اش", "آن", "اون", "همین", "همان", "همون", "قبلی", "بالا", "هم", "چطور", "برای",
)
HELP_TERMS = (
    "help", "what data", "which data", "what kpi", "which kpi", "what can you", "what do you have",
    "available kpi", "list kpi",
    "راهنما", "کمک", "چه داده", "چه اطلاعات", "چه kpi", "چه کی پی آی", "چه سوال", "چه چیزی",
    "چی داری", "چه داری", "لیست kpi",
)
# Questions the templates cannot answer -> hand to the LLM
COMPLEX_TERMS = (
    "correlation", "correlate", "forecast", "predict",
    "proportion", "weekday", "weekend", "growth rate", "compare with", "difference between",
    "همبستگی", "پیش بینی", "آخر هفته", "روزهای هفته", "اختلاف", "تفاوت",
)


def kpi_labels(keys: list[str], language: str) -> list[str]:
    return [(KPIS[k].label_fa if language == "fa" else KPIS[k].label_en) for k in keys if k in KPIS]
