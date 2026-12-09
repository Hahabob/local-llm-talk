#!/usr/bin/env python3
"""Test the name-cleaning logic against known-failing examples."""

import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from organize import slugify, make_new_name
from datetime import datetime

mod_date = datetime(2026, 11, 1)

print("=== slugify: stripping date tokens from model output ===")
slug_tests = [
    # (text, ext_for_stripping, expected)
    ("2026-11-api-gateway-v2-6-9-0-package", "", "api-gateway-v2-6-9-0-package"),
    ("2026-11-time-tracker-demo", "", "time-tracker-demo"),
    ("ollama-installer-dmg", ".dmg", "ollama-installer"),
    ("gap-analysis-time-tracker-v2-xlsx", ".xlsx", "gap-analysis-time-tracker-v2"),
]

all_pass = True
for text, ext, want in slug_tests:
    got = slugify(text, max_len=100, ext=ext)
    status = "PASS" if got == want else f"FAIL (got '{got}')"
    print(f"  slugify('{text}', ...) → '{got}' — {status}")
    if got != want:
        all_pass = False

print()
print("=== make_new_name: no double dates? ===")
nm_tests = [
    ("2026-11-api-gateway-v2-6-9-0-package", ".zip"),
    ("2026-11-time-tracker-demo", ".html"),
    ("2026-11-gap-analysis-time-tracker", ".xlsx"),
    ("2026-02-zoom-installer", ".pkg"),
    ("2026-08-downloaded-system-logs", ".json"),
    ("2026-10-menu-icon", ".svg"),
]

for desc, ext in nm_tests:
    result = make_new_name(mod_date, desc, ext=ext)
    has_double = re.search(r"(2026-\d{2}-){2}", result) is not None
    status = "PASS" if not has_double else f"FAIL (double date)"
    print(f"  make_new_name('{desc}') → '{result}' — {status}")
    if has_double:
        all_pass = False

print()
if all_pass:
    print("ALL TESTS PASSED ✓")
else:
    print("SOME TESTS FAILED ✗")
