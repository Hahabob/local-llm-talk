"""Compare local models on the jobs this talk needs.

Runs the same 5 prompts (Hebrew + English chat, an email to classify, a bank line
to categorize) against each model, then prints speed, whether the JSON answers
were valid and correct, and the chat answers so a person can judge the Hebrew.

Usage:  uv run python scripts/model_smoke.py qwen3.6:35b gemma4:26b gpt-oss:20b
Writes: data/model-smoke-results.md
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import ollama

CHAT_PROMPTS = [
    ("he-advice", "מה ההבדל בין משכנתא בריבית קבועה למשכנתא בריבית משתנה? ענה בשלוש שורות."),
    ("he-write", "כתוב הודעת וואטסאפ קצרה ומנומסת לבעל הדירה שהמזגן התקלקל ואני צריך טכנאי השבוע."),
    ("en-explain", "In 3 sentences: why would someone run an AI model on their own laptop instead of the cloud?"),
]

EMAIL_CATEGORIES = ["Bills", "Work", "Newsletters & Promos", "Notifications", "Personal", "Other"]
EXPENSE_CATEGORIES = [
    "Groceries", "Restaurants & Cafes", "Transport & Fuel", "Shopping", "Bills & Utilities", "Health",
    "Entertainment & Subscriptions", "Kids & Education", "Transfers", "Income", "Other",
]

JSON_TASKS = [
    {
        "id": "email",
        "expected": {"category": "Bills"},
        "prompt": (
            "Classify this email. Categories: " + ", ".join(EMAIL_CATEGORIES) + ".\n\n"
            "From: חברת החשמל <noreply@iec.example>\n"
            "Subject: החשבון התקופתי שלך מוכן לצפייה\n"
            "Body: שלום, החשבון לתקופה ספטמבר-אוקטובר בסך 412.30 ש\"ח מוכן לצפייה. "
            "התשלום יבוצע בהוראת קבע ב-15 לחודש."
        ),
        "schema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": EMAIL_CATEGORIES},
                "needs_reply": {"type": "boolean"},
            },
            "required": ["category", "needs_reply"],
        },
    },
    {
        "id": "expense",
        "expected": {"category": "Groceries"},
        "prompt": (
            "Categorize this Israeli bank card transaction. Categories: " + ", ".join(EXPENSE_CATEGORIES) + ".\n\n"
            "Description: שופרסל דיל רמת גן\nAmount: -386.40 ILS"
        ),
        "schema": {
            "type": "object",
            "properties": {"category": {"type": "string", "enum": EXPENSE_CATEGORIES}},
            "required": ["category"],
        },
    },
]


def chat(model: str, prompt: str, fmt: dict | None = None) -> tuple[str, float, float]:
    """Return (text, seconds, tokens_per_second). Tries to turn thinking off; some models refuse."""
    kwargs = dict(model=model, messages=[{"role": "user", "content": prompt}],
                  options={"num_ctx": 8192, "temperature": 0})
    if fmt is not None:
        kwargs["format"] = fmt
    start = time.perf_counter()
    try:
        resp = ollama.chat(**kwargs, think=False)
    except Exception:
        resp = ollama.chat(**kwargs)
    seconds = time.perf_counter() - start
    tps = (resp.eval_count or 0) / ((resp.eval_duration or 1) / 1e9)
    return resp.message.content, seconds, tps


def run_model(model: str) -> list[str]:
    out = [f"## {model}", ""]
    speeds, json_ok, json_right = [], 0, 0

    # Warm-up so load time doesn't count against speed.
    chat(model, "Say OK.")

    for pid, prompt in CHAT_PROMPTS:
        text, secs, tps = chat(model, prompt)
        speeds.append(tps)
        out += [f"**{pid}** ({secs:.1f}s, {tps:.0f} tok/s)", "", text.strip(), ""]

    for task in JSON_TASKS:
        text, secs, tps = chat(model, task["prompt"], task["schema"])
        speeds.append(tps)
        try:
            data = json.loads(text)
            json_ok += 1
            right = all(data.get(k) == v for k, v in task["expected"].items())
            json_right += right
            verdict = "correct" if right else f"wrong (expected {task['expected']})"
        except json.JSONDecodeError:
            data, verdict = text, "INVALID JSON"
        out += [f"**{task['id']}** ({secs:.1f}s): `{json.dumps(data, ensure_ascii=False)}` — {verdict}", ""]

    avg = sum(speeds) / len(speeds)
    summary = f"| {model} | {avg:.0f} | {json_ok}/{len(JSON_TASKS)} | {json_right}/{len(JSON_TASKS)} |"
    return [summary, *out]


def main() -> None:
    models = sys.argv[1:]
    if not models:
        sys.exit("Usage: uv run python scripts/model_smoke.py <model> [<model> ...]")
    try:
        ollama.list()
    except Exception:
        sys.exit("Ollama isn't running — open the Ollama app and try again.")

    summaries, details = [], []
    for model in models:
        print(f"Testing {model} ...", flush=True)
        summary, *detail = run_model(model)
        summaries.append(summary)
        details += detail

    report = [
        "# Model smoke test",
        "",
        "| Model | Avg tok/s | Valid JSON | Correct JSON |",
        "|---|---|---|---|",
        *summaries,
        "",
        *details,
    ]
    path = Path(__file__).resolve().parent.parent / "data" / "model-smoke-results.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report[:4 + len(summaries)]))
    print(f"\nFull answers saved to {path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path}")


if __name__ == "__main__":
    main()
