"""👍 / 👎 verified question library: storage, similarity, prompt block and API endpoint."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from src.api.app import AnalysisRequest, FeedbackRequest, _remember_answer, feedback
from src.semantic.verified import VerifiedLibrary, examples_block

SQL = "SELECT SUM([payload_gb]) FROM telecom.mtn_province_daily WHERE [province] = N'Tehran'"


def _answer(question: str, sql: str = SQL) -> dict:
    return {"question": question, "language": "en", "mode": "quick", "headline": "x", "sql": sql}


def test_approve_saves_and_replaces_the_same_question(tmp_path):
    lib = VerifiedLibrary(tmp_path)
    lib.approve(_answer("Tehran 4G payload last 30 days"), "owner")
    lib.approve(_answer("tehran 4g payload, last 30 days?", SQL + " AND 1=1"), "owner")
    assert len(lib.examples) == 1 and lib.examples[0]["sql"].endswith("1=1")
    assert len(VerifiedLibrary(tmp_path).examples) == 1  # persisted
    with pytest.raises(ValueError):
        lib.approve(_answer("q", sql=""))


def test_similar_finds_close_questions_only(tmp_path):
    lib = VerifiedLibrary(tmp_path)
    lib.approve(_answer("Tehran 4G payload last 30 days"))
    lib.approve(_answer("worst Isfahan 4G DL throughput sectors"))
    lib.approve(_answer("MTN vs MCI market share by province"))
    found = lib.similar("4G payload of Tehran in the last 30 days")
    assert [e["question"] for e in found] == ["Tehran 4G payload last 30 days"]
    assert lib.similar("VoLTE drop rate Yazd") == []
    block = examples_block(found)
    assert "VERIFIED EXAMPLES" in block and SQL in block


def test_reject_goes_to_candidates_not_examples(tmp_path):
    lib = VerifiedLibrary(tmp_path)
    lib.reject(_answer("median of provinces"), "should be across provinces")
    assert lib.examples == []
    text = (tmp_path / "feedback_candidates.yaml").read_text(encoding="utf-8")
    assert "should be across provinces" in text and "status: open" in text


def test_feedback_endpoint(tmp_path):
    app = SimpleNamespace(state=SimpleNamespace())
    serialized = {"report": "**Tehran payload 5 PB**\nmore", "language": "en", "mode": "quick",
                  "intent": {"sql": SQL}}
    _remember_answer(app, AnalysisRequest(question="Tehran payload"), serialized)
    request = SimpleNamespace(app=app)
    lib = VerifiedLibrary(tmp_path)
    with patch("src.api.app.shared_library", return_value=lib):
        assert feedback(FeedbackRequest(answer_id=serialized["answer_id"], vote="up"), request)["saved"] == "up"
        assert lib.examples[0]["headline"] == "**Tehran payload 5 PB**"
        with pytest.raises(HTTPException):  # 👎 needs a comment
            feedback(FeedbackRequest(answer_id=serialized["answer_id"], vote="down"), request)
        with pytest.raises(HTTPException):
            feedback(FeedbackRequest(answer_id="gone", vote="up"), request)
