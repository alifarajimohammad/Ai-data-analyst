"""DATA_MODE=demo: the app reads only the synthetic demo database and its three tables."""

import pytest

from src.config.settings import DatabaseSettings
from src.semantic.telecom import DEMO_CATALOG, check_tables, load_telecom_catalog

DEMO_TABLES = {"telecom.mtn_province_daily", "telecom.operator_compare_daily", "dbo.iran_ps_province_daily"}


def _db(**env) -> DatabaseSettings:
    return DatabaseSettings(DB_NAME="ALI", DB_SERVER="srv", DB_DRIVER="drv", DATABASE_URL="", **env)


def test_real_mode_is_the_default():
    db = _db()
    assert not db.demo
    assert "DATABASE=ALI;" in db.connection_string()


def test_demo_mode_switches_the_database():
    db = _db(DATA_MODE="Demo", DEMO_DB_NAME="ALI_DEMO")
    assert db.demo
    assert "DATABASE=ALI_DEMO;" in db.connection_string()


def test_demo_mode_refuses_the_real_database_name():
    with pytest.raises(ValueError, match="must differ"):
        _db(DATA_MODE="demo", DEMO_DB_NAME="ali").connection_string()


def test_demo_mode_refuses_database_url():
    db = DatabaseSettings(DATA_MODE="demo", DATABASE_URL="DRIVER=x;SERVER=y;DATABASE=ALI")
    with pytest.raises(ValueError, match="DATABASE_URL"):
        db.connection_string()


def test_unknown_mode_is_rejected():
    with pytest.raises(ValueError, match="DATA_MODE"):
        _db(DATA_MODE="fake")


@pytest.mark.skipif(not DEMO_CATALOG.exists(), reason="run scripts/make_demo_data.py first")
def test_demo_catalog_lists_only_demo_tables():
    demo = load_telecom_catalog(demo=True)
    assert demo.header.get("data_mode") == "demo"
    assert demo.physical_tables() == DEMO_TABLES
    assert demo.provinces  # header (provinces, naming, rules) is kept
    assert len(load_telecom_catalog(demo=False).tables) > len(demo.tables)


@pytest.mark.skipif(not DEMO_CATALOG.exists(), reason="run scripts/make_demo_data.py first")
def test_sql_guard_blocks_real_tables_in_demo_mode():
    allowed = load_telecom_catalog(demo=True).physical_tables()
    assert check_tables("SELECT TOP 5 * FROM telecom.operator_compare_daily", allowed) == ""
    real = next(t.physical for t in load_telecom_catalog(demo=False).tables.values()
                if t.physical.lower() not in DEMO_TABLES)
    assert "not in the telecom catalog" in check_tables(f"SELECT TOP 5 * FROM {real}", allowed)
    assert check_tables("SELECT * FROM ALI.telecom.mtn_province_daily", allowed)  # other database
