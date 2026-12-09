# Local LLM talk: the code

Code from the team talk *Your AI, your machine* (10 Dec 2026). Everything here talks to [Ollama](https://ollama.com) on your own computer (`localhost:11434`). No cloud AI, no API key.

Tested on a MacBook Pro (M4 Pro, 48 GB) with `qwen3.6:35b`. You need [Ollama](https://ollama.com/download) with a model pulled, and [uv](https://docs.astral.sh/uv/).

There are two things in here:

| Folder | What it is | Status |
|---|---|---|
| `src/localllm/triage` | **Gmail labeler.** Reads new mail every 15 minutes, asks the local model what each email is, and adds Gmail labels. | Works. Tested on my own inbox. |
| `organizer-experiment/` | **The Downloads organizer** from the talk. Qwen 3.6 wrote it on my laptop, with Claude reviewing. | An experiment. Read the warning below before running it. |

## Gmail labeler

It adds one topic label per email (`AI/Bills`, `AI/Work`, `AI/Personal`, `AI/Notifications`, `AI/Newsletters & Promos`, `AI/Other`), plus `AI/Needs Reply` when someone is waiting for you. In my test it took about a second per email.

**Where your mail goes:** the program logs in to Gmail over IMAP with an app password. It sends each email's text only to Ollama on your own machine. Your settings live in `.env`, which never leaves your computer and is git-ignored.

### Set up (Mac)

1. Install the parts:
   ```bash
   uv sync
   ```
2. Make a Gmail **app password**. Turn on 2-Step Verification, then go to [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords). Check the avatar in the top-right first: Google makes the code for whichever account is active in that tab. Treat the code like a password; it gives full access to the mailbox.
3. Save your settings:
   ```bash
   cp .env.example .env && open -e .env
   ```
   Fill in `GMAIL_REAL_ADDRESS`, `GMAIL_REAL_APP_PASSWORD` and `OLLAMA_MODEL` (for example `qwen3.6:35b`).
4. Check the login. It should end with `login OK`:
   ```bash
   uv run python scripts/check_gmail.py real
   ```
5. Try it without changing anything:
   ```bash
   uv run python -m localllm.triage.run --account real --days 3 --dry-run
   ```
6. Start from now, so your old mail isn't labelled:
   ```bash
   uv run python -m localllm.triage.run --account real --days 7 --start-from-now
   ```
7. Run it every 15 minutes (a macOS LaunchAgent):
   ```bash
   uv run python -m localllm.triage.schedule install
   ```
   Check on it with `schedule status`, and stop it with `schedule uninstall`. Its log is `data/triage-schedule.log`.

To remove everything it added, delete the `AI` label in Gmail. Your emails stay.

### Extras

- `uv run python -m localllm.triage.sample make`, then `... sample score`: hand-check 50 labelled emails and get an accuracy number.
- `uv run python scripts/model_smoke.py qwen3.6:35b gemma4:26b`: run the same five prompts (Hebrew and English) on several models and compare.
- `uv run python -m localllm.triage.seed_demo`: fills a **separate demo** Gmail account with the 24 fake emails in `demo/demo_emails.json` (set the `GMAIL_DEMO_*` values in `.env`). Then `scripts/demo_score.py` scores the labels against what each fake email was meant to be.

### Tests

```bash
uv run pytest
```

Tests that need a running Ollama are skipped by default; run them with `uv run pytest -m live`.

## The organizer experiment

> **Warning.** This is the code the local model wrote during the experiment in the talk, kept as it was. It is not a finished tool. In some cases it can still overwrite a file. Only run it on a **copy** of a folder, never on your real Downloads.

It reads each file (not just the name), picks a folder (`Documents/Bills & Receipts`, `Images/Screenshots`, `Installers` and so on) and a readable new name.

```bash
cd organizer-experiment
uv run organize.py ~/some-test-copy           # dry run: writes plan.json, moves nothing
uv run organize.py ~/some-test-copy --apply   # moves the files as planned
uv run organize.py ~/some-test-copy --undo    # puts everything back
```

The model's name and address come from `OLLAMA_MODEL` and `OLLAMA_BASE_URL` (defaults: `qwen3.6:35b`, `http://localhost:11434`). It took about 20–25 seconds per file on my laptop.
