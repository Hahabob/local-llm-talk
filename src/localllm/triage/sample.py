"""Hand-check the model on your real inbox.

    uv run python -m localllm.triage.sample make [--n 50]   # writes data/handcheck.csv
    (open it, fill the correct_category column, save as CSV)
    uv run python -m localllm.triage.sample score           # prints accuracy
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter
from pathlib import Path

from localllm.llm import FriendlyError, friendly_main

COLUMNS = ["msgid", "sender", "subject", "summary", "model_category", "correct_category"]
LOG = Path("data/triage_log_real.jsonl")
SHEET = Path("data/handcheck.csv")


def make(log_path: Path, out_path: Path, n: int = 50, seed: int = 42) -> int:
    if not log_path.exists():
        raise FriendlyError(f"No triage log yet at {log_path} — run the triage on your real inbox first.")
    entries = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    picked = random.Random(seed).sample(entries, min(n, len(entries)))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:  # -sig so Excel/Numbers show Hebrew
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for e in picked:
            writer.writerow([e["msgid"], e["sender"], e["subject"], e["summary"], e["category"], ""])
    return len(picked)


def score(sheet_path: Path) -> str:
    rows = list(csv.DictReader(sheet_path.open(encoding="utf-8-sig")))
    filled = [r for r in rows if r["correct_category"].strip()]
    blank = len(rows) - len(filled)
    right = [r for r in filled if r["correct_category"].strip().lower() == r["model_category"].strip().lower()]
    misses = Counter(f'{r["model_category"]} → {r["correct_category"].strip()}' for r in filled if r not in right)
    pct = round(100 * len(right) / len(filled)) if filled else 0
    lines = [f"accuracy: {len(right)}/{len(filled)} ({pct}%)"]
    if blank:
        lines.append(f"({blank} left blank, not counted)")
    lines += [f"  {count}× {pair}" for pair, count in misses.most_common()]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Hand-check the triage on your real inbox.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    make_p = sub.add_parser("make", help="pick a random sample to check")
    make_p.add_argument("--n", type=int, default=50)
    sub.add_parser("score", help="score the filled-in sheet")
    args = parser.parse_args()
    if args.cmd == "make":
        count = make(LOG, SHEET, n=args.n)
        print(f"Wrote {count} emails to {SHEET}. Fill in the correct_category column, save as CSV, then run: score")
    else:
        if not SHEET.exists():
            raise FriendlyError(f"{SHEET} not found — run 'make' first.")
        print(score(SHEET))


if __name__ == "__main__":
    friendly_main(main)
