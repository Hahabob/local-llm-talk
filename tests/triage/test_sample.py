import csv
import json

from localllm.triage import sample


def write_log(path, n):
    with path.open("w", encoding="utf-8") as f:
        for i in range(n):
            f.write(json.dumps({"msgid": str(i), "date": "2026-11-27T10:00:00", "sender": f"s{i}@x.example",
                                "subject": f"subj {i}", "category": "Work", "needs_reply": False,
                                "summary": f"sum {i}", "seconds": 1.0}, ensure_ascii=False) + "\n")


def test_make_samples_n_rows_reproducibly(tmp_path):
    log = tmp_path / "log.jsonl"
    write_log(log, 200)
    out1, out2 = tmp_path / "a.csv", tmp_path / "b.csv"
    sample.make(log, out1, n=50)
    sample.make(log, out2, n=50)
    rows = list(csv.DictReader(out1.open(encoding="utf-8-sig")))
    assert len(rows) == 50
    assert list(rows[0]) == ["msgid", "sender", "subject", "summary", "model_category", "correct_category"]
    assert all(r["correct_category"] == "" for r in rows)
    assert out1.read_text(encoding="utf-8-sig") == out2.read_text(encoding="utf-8-sig")


def test_make_with_fewer_emails_than_n_takes_all(tmp_path):
    log = tmp_path / "log.jsonl"
    write_log(log, 7)
    out = tmp_path / "a.csv"
    sample.make(log, out, n=50)
    assert len(list(csv.DictReader(out.open(encoding="utf-8-sig")))) == 7


def test_score_counts_matches_and_skips_blanks(tmp_path):
    path = tmp_path / "h.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["msgid", "sender", "subject", "summary", "model_category", "correct_category"])
        w.writerow(["1", "", "", "", "Bills", "Bills"])
        w.writerow(["2", "", "", "", "Work", "work "])
        w.writerow(["3", "", "", "", "Work", "Personal"])
        w.writerow(["4", "", "", "", "Personal", ""])
    report = sample.score(path)
    assert "accuracy: 2/3 (67%)" in report
    assert "Work → Personal" in report
    assert "1 left blank" in report
