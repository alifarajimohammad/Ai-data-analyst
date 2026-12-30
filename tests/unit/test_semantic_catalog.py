"""Semantic catalog is loadable and agrees with known source-table contracts."""

from src.semantic.catalog import load_catalog, validate_catalog_tables


def test_catalog_contains_current_tables_kpis_and_sector_count() -> None:
    catalog = load_catalog()

    assert "IRAN_PS_Province_Daily" in catalog["tables"]
    assert "TH_H_LTE_Sec_Counter_Hourly" in catalog["tables"]
    assert "sector_throughput" in catalog["kpis"]
    assert "distinct_sector_count" in catalog["metrics"]


def test_catalog_table_validation_reports_missing_columns() -> None:
    errors = validate_catalog_tables({
        "IRAN_PS_Province_Daily": ["Date", "NE"],
        "TH_H_LTE_Sec_Counter_Hourly": ["Date"],
        "TH_E_LTE_Sec_Counter_Hourly": ["Date", "SECTOR"],
    })

    assert errors == ["Missing column: TH_H_LTE_Sec_Counter_Hourly.SECTOR"]
