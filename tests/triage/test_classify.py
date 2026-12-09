from datetime import datetime

import pytest

from localllm import llm
from localllm.triage import classify
from localllm.triage.classify import Category, EmailMsg, TriageResult, classify_email, labels_for


def msg(body: str = "hello", subject: str = "Hi") -> EmailMsg:
    return EmailMsg(uid="1", sender="a@b.example", subject=subject, date=datetime(2026, 11, 24), body=body)


@pytest.fixture
def captured(monkeypatch):
    prompts = []

    def fake_ask_json(prompt, schema, **kwargs):
        prompts.append(prompt)
        return TriageResult(category=Category.WORK, needs_reply=False, summary="s")

    monkeypatch.setattr(classify, "ask_json", fake_ask_json)
    return prompts


def test_body_truncated_to_2000_chars(captured):
    classify_email(msg(body="ש" * 5000))
    assert captured[0].count("ש") == 2000


def test_empty_body_still_classified(captured):
    result = classify_email(msg(body=""))
    assert "(no text body)" in captured[0]
    assert result.category == Category.WORK


def test_invalid_model_output_falls_back_to_other(monkeypatch):
    def bad(prompt, schema, **kwargs):
        raise ValueError("junk")

    monkeypatch.setattr(classify, "ask_json", bad)
    assert classify_email(msg()) == TriageResult(
        category=Category.OTHER, needs_reply=False, summary="(could not classify)"
    )


def test_ollama_unavailable_propagates(monkeypatch):
    def down(prompt, schema, **kwargs):
        raise llm.OllamaUnavailable()

    monkeypatch.setattr(classify, "ask_json", down)
    with pytest.raises(llm.OllamaUnavailable):
        classify_email(msg())


def test_long_summary_is_truncated_not_rejected():
    result = TriageResult.model_validate_json('{"category": "Work", "needs_reply": false, "summary": "%s"}' % ("a" * 300))
    assert len(result.summary) == 120


def test_labels_for_topic_only():
    assert labels_for(TriageResult(category=Category.BILLS, needs_reply=False, summary="x")) == ["AI/Bills"]


def test_labels_for_adds_needs_reply_on_top_of_topic():
    result = TriageResult(category=Category.WORK, needs_reply=True, summary="x")
    assert labels_for(result) == ["AI/Work", "AI/Needs Reply"]


def test_needs_reply_is_not_a_topic():
    assert "Needs Reply" not in {c.value for c in Category}


@pytest.mark.live
def test_classify_live_hebrew_bill():
    import os

    if not os.getenv("OLLAMA_MODEL"):
        pytest.skip("set OLLAMA_MODEL in .env")
    bill = EmailMsg(
        uid="1",
        sender="חברת החשמל <noreply@iec.example>",
        subject="החשבון התקופתי שלך מוכן לצפייה",
        date=datetime(2026, 11, 20),
        body="שלום, החשבון לתקופה ספטמבר-אוקטובר בסך 412.30 ש\"ח מוכן לצפייה. התשלום יבוצע בהוראת קבע ב-15 לחודש.",
    )
    assert classify_email(bill).category == Category.BILLS
