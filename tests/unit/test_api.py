"""Tests for API result normalization and artifact safety."""

from datetime import date
from decimal import Decimal

from src.api.app import _json_value, _serialize_result, semantic_catalog, semantic_search
from src.graph.state import ChartArtifact, Clarification, ClarificationOption, Intent, QueryResult


def test_json_value_normalizes_database_types() -> None:
    assert _json_value({"day": date(2026, 6, 8), "value": Decimal("12.50")}) == {
        "day": "2026-06-08",
        "value": 12.5,
    }


def test_serialize_result_exposes_urls_not_local_paths() -> None:
    result = _serialize_result(
        {
            "report": "Answer",
            "language": "en",
            "intent": Intent(method="template", shape="series"),
            "query_result": QueryResult(
                columns=["province", "traffic"],
                rows=[{"province": "Esfahan", "traffic": Decimal("4.2")}],
                row_count=1,
            ),
            "charts": [ChartArtifact(path="output/chart_line.png", chart_type="line")],
            "excel_path": "output/report.xlsx",
        },
        elapsed=1.2349,
    )

    assert result["elapsed"] == 1.235
    assert result["charts"][0]["url"] == "/api/artifacts/chart_line.png"
    assert "path" not in result["charts"][0]
    assert result["excel_url"] == "/api/artifacts/report.xlsx"
    assert result["query_result"]["rows"][0]["traffic"] == 4.2


def test_serialize_result_includes_structured_clarification() -> None:
    result = _serialize_result(
        {
            "language": "en",
            "intent": Intent(method="clarification"),
            "clarification": Clarification(
                question="Which location did you mean?",
                options=[ClarificationOption(label="East Azarbaijan", value="I mean East Azarbaijan")],
            ),
        },
        elapsed=0.1,
    )

    assert result["clarification"]["question"] == "Which location did you mean?"
    assert result["clarification"]["options"][0]["value"] == "I mean East Azarbaijan"


def test_semantic_catalog_and_search_endpoints_use_shared_yaml() -> None:
    class State:
        semantic_catalog = None
        semantic_errors = []

    class App:
        state = State()

    class Request:
        app = App()

    catalog = semantic_catalog(Request())
    matches = semantic_search("چنتا سکتور", Request())

    assert catalog["version"] == 1
    assert "distinct_sector_count" in catalog["metrics"]
    assert matches["matches"][0]["id"] == "distinct_sector_count"
