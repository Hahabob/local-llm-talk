"""Fill the demo Gmail inbox with the fake emails in demo/demo_emails.json.

    uv run python -m localllm.triage.seed_demo [--reset]

Safe to run twice (emails already there are skipped). --reset first moves every
demo email to the trash and forgets which ones were triaged, for a fresh rehearsal.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, make_msgid
from pathlib import Path

from localllm.llm import FriendlyError, friendly_main
from localllm.triage.gmail import Mailbox

EMAILS_FILE = Path(__file__).resolve().parents[3] / "demo" / "demo_emails.json"
DATA_DIR = Path("data")


def load_emails(path: Path = EMAILS_FILE) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def _sent_at(email: dict) -> datetime:
    return datetime.now().astimezone() - timedelta(hours=email["hours_ago"])


def build_message(email: dict, to_addr: str) -> bytes:
    msg = EmailMessage()
    msg["From"] = formataddr((email["from_name"], email["from_addr"]))
    msg["To"] = to_addr
    msg["Subject"] = email["subject"]
    msg["Date"] = format_datetime(_sent_at(email))
    msg["Message-ID"] = make_msgid(domain="demo.example")
    msg["X-Demo-Id"] = email["id"]
    msg.set_content(email["body"])
    return msg.as_bytes()


def seed(mailbox, emails: list[dict], reset: bool, data_dir: Path, to_addr: str = "demo@example.com") -> int:
    """Append any demo emails not already in the inbox. Returns how many were added."""
    if reset:
        mailbox.delete(list(mailbox.find_demo_ids().values()))
        (data_dir / "triage_state_demo.json").unlink(missing_ok=True)
    present = mailbox.find_demo_ids()
    added = 0
    for email in emails:
        if email["id"] in present:
            continue
        mailbox.append(build_message(email, to_addr), _sent_at(email))
        added += 1
    return added


def main() -> None:
    parser = argparse.ArgumentParser(description="Fill the demo inbox with fake emails.")
    parser.add_argument("--reset", action="store_true", help="trash all demo emails first, then re-add them")
    args = parser.parse_args()
    address, password = os.getenv("GMAIL_DEMO_ADDRESS"), os.getenv("GMAIL_DEMO_APP_PASSWORD")
    if not address or not password:
        raise FriendlyError("Add GMAIL_DEMO_ADDRESS and GMAIL_DEMO_APP_PASSWORD to the .env file first.")
    emails = load_emails()
    with Mailbox(address, password.replace(" ", "")) as box:
        added = seed(box, emails, args.reset, DATA_DIR, to_addr=address)
    print(f"Added {added} demo emails ({len(emails) - added} were already there).")


if __name__ == "__main__":
    friendly_main(main)
