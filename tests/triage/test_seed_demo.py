import json
import re
from email import message_from_bytes, policy
from pathlib import Path

import pytest

from localllm.triage import seed_demo
from localllm.triage.classify import Category

EMAILS = seed_demo.load_emails()


class FakeMailbox:
    def __init__(self):
        self.inbox: dict[str, str] = {}  # demo id -> msgid
        self.deleted: list[str] = []
        self._next = 1

    def find_demo_ids(self) -> dict[str, str]:
        return dict(self.inbox)

    def append(self, raw: bytes, when) -> None:
        demo_id = message_from_bytes(raw, policy=policy.default)["X-Demo-Id"]
        self.inbox[demo_id] = str(self._next)
        self._next += 1

    def delete(self, msgids: list[str]) -> None:
        self.deleted += msgids
        self.inbox = {k: v for k, v in self.inbox.items() if v not in msgids}


def test_seed_twice_no_duplicates(tmp_path):
    box = FakeMailbox()
    seed_demo.seed(box, EMAILS, reset=False, data_dir=tmp_path)
    seed_demo.seed(box, EMAILS, reset=False, data_dir=tmp_path)
    assert len(box.inbox) == 24


def test_reset_then_seed_restores_24(tmp_path):
    box = FakeMailbox()
    seed_demo.seed(box, EMAILS, reset=False, data_dir=tmp_path)
    (tmp_path / "triage_state_demo.json").write_text('["1"]')
    seed_demo.seed(box, EMAILS, reset=True, data_dir=tmp_path)
    assert len(box.deleted) == 24
    assert len(box.inbox) == 24
    assert not (tmp_path / "triage_state_demo.json").exists()


def test_demo_emails_shape():
    assert len(EMAILS) == 24
    assert len({e["id"] for e in EMAILS}) == 24
    assert all(e["from_addr"].endswith(".example") for e in EMAILS)
    assert all(e["expected_category"] in {c.value for c in Category} for e in EMAILS)
    assert all(isinstance(e["expected_needs_reply"], bool) for e in EMAILS)
    assert sum(e["expected_needs_reply"] for e in EMAILS) == 6
    hebrew = sum(bool(re.search(r"[֐-׿]", e["subject"] + e["body"])) for e in EMAILS)
    assert 8 <= hebrew <= 12  # about 40%


def test_built_message_has_hebrew_sender_and_demo_id():
    raw = seed_demo.build_message(EMAILS[0], to_addr="demo@gmail.example")
    msg = message_from_bytes(raw, policy=policy.default)
    assert msg["X-Demo-Id"] == "bill-electric"
    assert "חשמל השרון" in str(msg["From"])
    assert "412.30" in msg.get_body().get_content()
