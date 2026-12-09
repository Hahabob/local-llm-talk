"""Sort recent Gmail with the local model.

    uv run python -m localllm.triage.run --account demo [--days 3] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import os
import time
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from localllm.llm import FriendlyError, friendly_main
from localllm.triage.classify import classify_email, labels_for
from localllm.triage.gmail import Mailbox, parse_message

DATA_DIR = Path("data")


def triage(mailbox, account: str, days: int, dry_run: bool, data_dir: Path,
           classify: Callable = classify_email, out: Callable = print, baseline: bool = False) -> dict[str, int]:
    """Classify and label every not-yet-processed inbox email from the last `days` days.

    With baseline=True, just remember every current email as already seen (no model, no labels),
    so that only mail arriving from now on gets sorted.
    """
    state_path = data_dir / f"triage_state_{account}.json"
    log_path = data_dir / f"triage_log_{account}.jsonl"
    done: set[str] = set(json.loads(state_path.read_text())) if state_path.exists() else set()

    if baseline:
        current = {msgid for msgid, _ in mailbox.inbox_since(days)}
        data_dir.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(sorted(done | current)))
        out(f"Marked {len(current - done)} existing emails as seen — only new mail will be sorted from now on.")
        return {}

    tally: Counter[str] = Counter()
    started = time.perf_counter()
    todo = [(msgid, raw) for msgid, raw in mailbox.inbox_since(days) if msgid not in done]
    out(f"{len(todo)} new emails")

    for msgid, raw in todo:
        msg = parse_message(raw, uid=msgid)
        t0 = time.perf_counter()
        result = classify(msg)
        seconds = round(time.perf_counter() - t0, 2)
        labels = labels_for(result)
        tally.update(labels)
        out(f"[{' + '.join(labels)}] {msg.subject[:70]}")
        if dry_run:
            continue
        for label in labels:
            mailbox.add_label(msgid, label)
        done.add(msgid)
        data_dir.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(sorted(done)))
        with log_path.open("a", encoding="utf-8") as log:
            log.write(json.dumps({
                "msgid": msgid, "date": msg.date.isoformat(), "sender": msg.sender, "subject": msg.subject,
                "category": result.category.value, "needs_reply": result.needs_reply,
                "summary": result.summary, "seconds": seconds,
            }, ensure_ascii=False) + "\n")

    total = time.perf_counter() - started
    for label, count in tally.most_common():
        out(f"  {count:4d}  {label}")
    if todo:
        out(f"Done in {total:.0f}s ({total / len(todo):.1f}s per email){' — dry run, nothing labeled' if dry_run else ''}")
    return dict(tally)


def main() -> None:
    parser = argparse.ArgumentParser(description="Sort recent Gmail with a local model.")
    parser.add_argument("--account", choices=["demo", "real"], required=True)
    parser.add_argument("--days", type=int, default=3)
    parser.add_argument("--dry-run", action="store_true", help="show what would happen; change nothing")
    parser.add_argument("--start-from-now", action="store_true",
                        help="mark current emails as seen without sorting them; only new mail gets sorted")
    args = parser.parse_args()

    prefix = f"GMAIL_{args.account.upper()}"
    address, password = os.getenv(f"{prefix}_ADDRESS"), os.getenv(f"{prefix}_APP_PASSWORD")
    if not address or not password:
        raise FriendlyError(f"Add {prefix}_ADDRESS and {prefix}_APP_PASSWORD to the .env file first.")
    print(f"--- {datetime.now():%Y-%m-%d %H:%M} · {args.account} inbox")
    with Mailbox(address, password.replace(" ", "")) as box:
        triage(box, args.account, args.days, args.dry_run, DATA_DIR, baseline=args.start_from_now)


if __name__ == "__main__":
    friendly_main(main)
