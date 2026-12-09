import plistlib
from pathlib import Path

from localllm.triage import schedule

PROJECT = Path("/Users/someone/dev/My Project")
UV = "/opt/homebrew/bin/uv"


def plist(account="real", minutes=15):
    return plistlib.loads(schedule.build_plist(PROJECT, UV, account=account, minutes=minutes))


def test_runs_triage_for_the_account_through_uv():
    assert plist()["ProgramArguments"] == [
        UV, "run", "--project", str(PROJECT), "python", "-m", "localllm.triage.run",
        "--account", "real", "--days", "2",
    ]


def test_every_15_minutes_from_the_project_folder():
    p = plist()
    assert p["StartInterval"] == 900
    assert p["RunAtLoad"] is True
    assert p["WorkingDirectory"] == str(PROJECT)


def test_output_goes_to_a_log_in_data():
    p = plist()
    assert p["StandardOutPath"] == str(PROJECT / "data" / "triage-schedule.log")
    assert p["StandardErrorPath"] == str(PROJECT / "data" / "triage-schedule.log")


def test_label_names_the_account():
    assert plist(account="demo")["Label"] == "com.localllm.triage.demo"
    assert schedule.label_for_account("real") == "com.localllm.triage.real"
