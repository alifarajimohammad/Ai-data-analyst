"""Load and validate the version-controlled YAML semantic catalog."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

CATALOG_PATH = Path(__file__).resolve().parents[2] / "semantic" / "catalog.yaml"


@lru_cache
def load_catalog() -> dict[str, Any]:
    with CATALOG_PATH.open("r", encoding="utf-8") as stream:
        catalog = yaml.safe_load(stream)
    if catalog.get("version") != 1:
        raise ValueError("Unsupported semantic catalog version.")
    if not catalog.get("tables") or not catalog.get("kpis"):
        raise ValueError("Semantic catalog must define tables and KPIs.")
    return catalog


def validate_catalog_tables(available: dict[str, list[str]]) -> list[str]:
    errors: list[str] = []
    for table, definition in load_catalog()["tables"].items():
        if table not in available:
            errors.append(f"Missing table: {table}")
            continue
        columns = set(available[table])
        for column in definition.get("natural_key", []):
            if column not in columns:
                errors.append(f"Missing column: {table}.{column}")
        for field in ("date_column", "entity_column"):
            column = definition.get(field)
            if column and column not in columns:
                errors.append(f"Missing column: {table}.{column}")
    return errors
