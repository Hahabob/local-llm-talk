"""Compare the demo-inbox triage log with what each fake email was meant to be.

Scores the topic label and the Needs Reply flag separately.
Usage: uv run python scripts/demo_score.py
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
emails = json.loads((ROOT / "demo/demo_emails.json").read_text("utf-8"))
log_path = ROOT / "data/triage_log_demo.jsonl"
if not log_path.exists():
    raise SystemExit("No demo triage log yet — run the triage on the demo account first (without --dry-run).")

latest = {}
for line in log_path.read_text("utf-8").splitlines():
    entry = json.loads(line)
    latest[entry["subject"]] = entry  # last run wins

topic_hits = reply_hits = 0
misses = []
for e in emails:
    got = latest.get(e["subject"])
    if got is None:
        misses.append(f"  {e['subject'][:55]!r}: not triaged")
        continue
    topic_ok = got["category"] == e["expected_category"]
    reply_ok = got["needs_reply"] == e["expected_needs_reply"]
    topic_hits += topic_ok
    reply_hits += reply_ok
    if not topic_ok:
        misses.append(f"  topic  {e['subject'][:55]!r}: expected {e['expected_category']}, got {got['category']}")
    if not reply_ok:
        misses.append(f"  reply  {e['subject'][:55]!r}: expected needs_reply={e['expected_needs_reply']}, "
                      f"got {got['needs_reply']}")

seconds = [latest[e["subject"]]["seconds"] for e in emails if e["subject"] in latest]
print(f"topic:       {topic_hits}/{len(emails)}")
print(f"needs reply: {reply_hits}/{len(emails)}")
if seconds:
    print(f"average {sum(seconds) / len(seconds):.1f}s per email")
print("\n".join(misses))
