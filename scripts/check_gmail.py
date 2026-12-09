"""Diagnose a Gmail login problem without showing any secret.

Usage: uv run python scripts/check_gmail.py demo     (or: real)
Prints the *shape* of what's in .env (never the values) and Gmail's exact reply.
"""

import imaplib
import os
import sys

from dotenv import load_dotenv

load_dotenv()
account = (sys.argv[1:] or ["demo"])[0].upper()
address = os.getenv(f"GMAIL_{account}_ADDRESS") or ""
raw_pw = os.getenv(f"GMAIL_{account}_APP_PASSWORD") or ""
password = raw_pw.replace(" ", "")

user, _, domain = address.partition("@")
print(f"address:  {user[:2]}***@{domain or '(no @domain!)'}  (length {len(address)})")
print(f"password: {len(password)} characters after removing spaces (an app password is 16)")
quoted = raw_pw[:1] in ("'", '"')
print(f"          letters only: {password.isalpha()}  ·  had spaces: {' ' in raw_pw}  ·  starts with a quote: {quoted}")
if address != address.strip() or raw_pw != raw_pw.strip():
    print("          ⚠ extra spaces at the start/end of a value")

try:
    imap = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    imap.login(address.strip(), password.strip())
    print("Gmail says: login OK ✅")
    imap.logout()
except imaplib.IMAP4.error as err:
    print(f"Gmail says: {err}")
