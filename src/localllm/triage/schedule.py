"""Run the Gmail triage automatically every few minutes (macOS launchd).

    uv run python -m localllm.triage.schedule install   [--account real] [--minutes 15]
    uv run python -m localllm.triage.schedule status    [--account real]
    uv run python -m localllm.triage.schedule uninstall [--account real]

It only runs while the Mac is awake and logged in, and needs the Ollama app running.
Output goes to data/triage-schedule.log.
"""

from __future__ import annotations

import argparse
import os
import plistlib
import shutil
import subprocess
from pathlib import Path

from localllm.llm import FriendlyError, friendly_main

PROJECT_DIR = Path(__file__).resolve().parents[3]
AGENTS_DIR = Path.home() / "Library" / "LaunchAgents"


def label_for_account(account: str) -> str:
    return f"com.localllm.triage.{account}"


def build_plist(project_dir: Path, uv_path: str, account: str = "real", minutes: int = 15) -> bytes:
    log = str(project_dir / "data" / "triage-schedule.log")
    return plistlib.dumps({
        "Label": label_for_account(account),
        "ProgramArguments": [uv_path, "run", "--project", str(project_dir), "python", "-m",
                             "localllm.triage.run", "--account", account, "--days", "2"],
        "WorkingDirectory": str(project_dir),
        "StartInterval": minutes * 60,
        "RunAtLoad": True,
        "StandardOutPath": log,
        "StandardErrorPath": log,
        "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
                                 "PYTHONUNBUFFERED": "1"},
    })


def _launchctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def install(account: str, minutes: int) -> None:
    uv = shutil.which("uv")
    if not uv:
        raise FriendlyError("Couldn't find uv — install it first (brew install uv).")
    label = label_for_account(account)
    target = AGENTS_DIR / f"{label}.plist"
    domain = f"gui/{os.getuid()}"
    (PROJECT_DIR / "data").mkdir(exist_ok=True)
    AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    _launchctl("bootout", f"{domain}/{label}")  # replace an older version if present
    target.write_bytes(build_plist(PROJECT_DIR, uv, account, minutes))
    result = _launchctl("bootstrap", domain, str(target))
    if result.returncode != 0:
        raise FriendlyError(f"macOS refused to start the schedule: {result.stderr.strip()}")
    print(f"Scheduled: the {account} inbox is sorted every {minutes} minutes (and once right now).")
    print("Log: data/triage-schedule.log  ·  stop it with: uv run python -m localllm.triage.schedule uninstall")


def uninstall(account: str) -> None:
    label = label_for_account(account)
    _launchctl("bootout", f"gui/{os.getuid()}/{label}")
    (AGENTS_DIR / f"{label}.plist").unlink(missing_ok=True)
    print(f"Stopped: the {account} inbox is no longer sorted automatically.")


def status(account: str) -> None:
    label = label_for_account(account)
    loaded = _launchctl("print", f"gui/{os.getuid()}/{label}").returncode == 0
    print(f"Schedule for {account}: {'ON' if loaded else 'OFF'}")
    log = PROJECT_DIR / "data" / "triage-schedule.log"
    if log.exists():
        print("Last lines of the log:")
        print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-8:]))


def main() -> None:
    parser = argparse.ArgumentParser(description="Sort Gmail automatically on a schedule.")
    parser.add_argument("action", choices=["install", "uninstall", "status"])
    parser.add_argument("--account", choices=["demo", "real"], default="real")
    parser.add_argument("--minutes", type=int, default=15)
    args = parser.parse_args()
    if args.action == "install":
        install(args.account, args.minutes)
    elif args.action == "uninstall":
        uninstall(args.account)
    else:
        status(args.account)


if __name__ == "__main__":
    friendly_main(main)
