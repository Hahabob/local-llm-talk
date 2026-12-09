import json
from email.mime.text import MIMEText

import pytest

from localllm.triage import run
from localllm.triage.classify import Category, TriageResult


def raw(subject: str) -> bytes:
    m = MIMEText("body", "plain", "utf-8")
    m["From"] = "a@b.example"
    m["Subject"] = subject
    m["Date"] = "Tue, 24 Nov 2026 10:00:00 +0200"
    return m.as_bytes()


class FakeMailbox:
    def __init__(self, n: int = 3):
        self.messages = [(str(100 + i), raw(f"mail {i}")) for i in range(n)]
        self.labels: list[tuple[str, str]] = []

    def inbox_since(self, days: int):
        return self.messages

    def add_label(self, msgid: str, label: str) -> None:
        self.labels.append((msgid, label))


def fake_classify(msg):
    return TriageResult(category=Category.BILLS, needs_reply=False, summary=f"sum {msg.subject}")


@pytest.fixture
def go(tmp_path):
    def _go(box, dry_run=False):
        return run.triage(box, account="demo", days=3, dry_run=dry_run, data_dir=tmp_path,
                          classify=fake_classify, out=lambda *a: None)
    return _go


def test_second_run_skips_processed(go, tmp_path):
    box = FakeMailbox()
    go(box)
    assert len(box.labels) == 3
    go(box)
    assert len(box.labels) == 3
    state = json.loads((tmp_path / "triage_state_demo.json").read_text())
    assert sorted(state) == ["100", "101", "102"]


def test_dry_run_labels_nothing_and_saves_no_state(go, tmp_path):
    box = FakeMailbox()
    go(box, dry_run=True)
    assert box.labels == []
    assert not (tmp_path / "triage_state_demo.json").exists()


def test_log_line_written_per_email(go, tmp_path):
    go(FakeMailbox())
    lines = (tmp_path / "triage_log_demo.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    assert set(json.loads(lines[0])) == {
        "msgid", "date", "sender", "subject", "category", "needs_reply", "summary", "seconds"
    }


def test_labels_use_ai_prefix(go):
    box = FakeMailbox(1)
    go(box)
    assert box.labels == [("100", "AI/Bills")]


def test_tally_counts_per_label(go):
    tally = go(FakeMailbox())
    assert tally == {"AI/Bills": 3}


def test_baseline_marks_existing_mail_seen_without_labeling(tmp_path):
    box = FakeMailbox(3)
    calls = []
    run.triage(box, account="real", days=7, dry_run=False, data_dir=tmp_path,
               classify=lambda m: calls.append(m), out=lambda *a: None, baseline=True)
    assert box.labels == [] and calls == []
    assert sorted(json.loads((tmp_path / "triage_state_real.json").read_text())) == ["100", "101", "102"]
    box.messages.append(("200", raw("brand new")))
    run.triage(box, account="real", days=7, dry_run=False, data_dir=tmp_path,
               classify=fake_classify, out=lambda *a: None)
    assert box.labels == [("200", "AI/Bills")]


def test_needs_reply_email_gets_both_labels(tmp_path):
    box = FakeMailbox(1)

    def asks(msg):
        return TriageResult(category=Category.WORK, needs_reply=True, summary="s")

    tally = run.triage(box, account="demo", days=3, dry_run=False, data_dir=tmp_path,
                       classify=asks, out=lambda *a: None)
    assert box.labels == [("100", "AI/Work"), ("100", "AI/Needs Reply")]
    assert tally == {"AI/Work": 1, "AI/Needs Reply": 1}
