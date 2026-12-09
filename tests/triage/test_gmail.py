from pathlib import Path

from localllm.triage.gmail import imap_label, parse_message

FIXTURES = Path(__file__).parent.parent / "fixtures" / "emails"


def parse(name: str):
    return parse_message((FIXTURES / name).read_bytes(), uid="42")


def test_windows_1255_body_decodes():
    msg = parse("win1255.eml")
    assert "שלום, החשבון שלך מוכן" in msg.body
    assert msg.uid == "42"


def test_rfc2047_hebrew_subject_decodes():
    assert parse("rfc2047_subject.eml").subject == "תזכורת: פגישה מחר"


def test_html_only_becomes_text():
    body = parse("html_only.eml").body
    assert "Big Sale" in body and "50% off" in body and "everything" in body
    assert "<" not in body
    assert "color:red" not in body


def test_imap_label_escapes_ampersand_and_quotes():
    assert imap_label("AI/Newsletters & Promos") == '"AI/Newsletters &- Promos"'


def test_imap_label_encodes_hebrew_as_modified_utf7():
    assert imap_label("AI/חשבונות") == '"AI/&BdcF6QXRBdUF4AXVBeo-"'


def test_attachment_only_has_empty_body():
    msg = parse("attachment_only.eml")
    assert msg.body == ""
    assert msg.subject == "Scanned document"
