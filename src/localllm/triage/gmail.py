"""Read and label Gmail over IMAP, and turn raw messages into EmailMsg."""

from __future__ import annotations

import base64
import imaplib
import re
import socket
from datetime import datetime
from email import message_from_bytes, policy
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

from localllm.llm import FriendlyError
from localllm.triage.classify import EmailMsg

GMAIL_HOST = "imap.gmail.com"
FALLBACK_CHARSETS = ("utf-8", "windows-1255", "latin-1")


class GmailLoginFailed(FriendlyError):
    def __init__(self) -> None:
        super().__init__("Gmail rejected the login — check the app password in .env")


class GmailUnreachable(FriendlyError):
    def __init__(self) -> None:
        super().__init__("Couldn't reach Gmail — check your internet connection.")


# ---------- parsing ----------

class _TextExtractor(HTMLParser):
    SKIP = {"style", "script", "head"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skipping += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skipping:
            self._skipping -= 1

    def handle_data(self, data):
        if not self._skipping:
            self.parts.append(data)


def _html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def _decode_part(part) -> str:
    try:
        return part.get_content()
    except (LookupError, UnicodeDecodeError):
        payload = part.get_payload(decode=True) or b""
        for charset in FALLBACK_CHARSETS:
            try:
                return payload.decode(charset)
            except UnicodeDecodeError:
                continue
        return payload.decode("latin-1", errors="replace")


def parse_message(raw: bytes, uid: str) -> EmailMsg:
    msg = message_from_bytes(raw, policy=policy.default)
    body_part = msg.get_body(preferencelist=("plain", "html"))
    body = ""
    if body_part is not None:
        text = _decode_part(body_part)
        body = _html_to_text(text) if body_part.get_content_subtype() == "html" else text.strip()
    try:
        date = parsedate_to_datetime(msg["Date"])
    except (TypeError, ValueError):
        date = datetime.now()
    return EmailMsg(uid=uid, sender=str(msg["From"] or ""), subject=str(msg["Subject"] or ""), date=date, body=body)


# ---------- IMAP ----------

def imap_label(label: str) -> str:
    """Quote a label for IMAP, encoding it as modified UTF-7 (RFC 3501 §5.1.3)."""
    out, run = [], []

    def flush():
        if run:
            b64 = base64.b64encode("".join(run).encode("utf-16-be")).decode().rstrip("=").replace("/", ",")
            out.append(f"&{b64}-")
            run.clear()

    for ch in label:
        if 0x20 <= ord(ch) <= 0x7E:
            flush()
            out.append("&-" if ch == "&" else ch)
        else:
            run.append(ch)
    flush()
    encoded = "".join(out).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{encoded}"'


_MSGID = re.compile(rb"X-GM-MSGID (\d+)")
_UID = re.compile(rb"UID (\d+)")


class Mailbox:
    """A Gmail inbox. Use as a context manager: `with Mailbox(addr, app_pw) as box: ...`"""

    def __init__(self, address: str, app_password: str) -> None:
        self.address = address
        self._password = app_password
        self._imap: imaplib.IMAP4_SSL | None = None
        self._uids: dict[str, str] = {}  # Gmail message id -> IMAP UID

    def __enter__(self) -> "Mailbox":
        try:
            self._imap = imaplib.IMAP4_SSL(GMAIL_HOST, 993)
        except (socket.gaierror, OSError):
            raise GmailUnreachable() from None
        try:
            self._imap.login(self.address, self._password)
        except imaplib.IMAP4.error:
            raise GmailLoginFailed() from None
        self._imap.select("INBOX")
        return self

    def __exit__(self, *exc) -> None:
        if self._imap is not None:
            try:
                self._imap.logout()
            except (imaplib.IMAP4.error, OSError):
                pass

    @property
    def imap(self) -> imaplib.IMAP4_SSL:
        assert self._imap is not None, "use Mailbox as a context manager"
        return self._imap

    def inbox_since(self, days: int) -> list[tuple[str, bytes]]:
        typ, data = self.imap.uid("SEARCH", None, "X-GM-RAW", f'"newer_than:{days}d"')
        uids = data[0].split() if typ == "OK" and data and data[0] else []
        if not uids:
            return []
        typ, data = self.imap.uid("FETCH", b",".join(uids).decode(), "(X-GM-MSGID BODY.PEEK[])")
        messages = []
        for item in data:
            if not isinstance(item, tuple):
                continue
            header, raw = item
            msgid, uid = _MSGID.search(header), _UID.search(header)
            if msgid and uid:
                self._uids[msgid.group(1).decode()] = uid.group(1).decode()
                messages.append((msgid.group(1).decode(), raw))
        return messages

    def add_label(self, msgid: str, label: str) -> None:
        uid = self._uids.get(msgid)
        if uid is None:
            typ, data = self.imap.uid("SEARCH", None, "X-GM-MSGID", msgid)
            uid = data[0].split()[0].decode()
        self.imap.create(imap_label(label))  # "NO" if it already exists; that's fine
        self.imap.uid("STORE", uid, "+X-GM-LABELS", f"({imap_label(label)})")

    def find_demo_ids(self) -> dict[str, str]:
        """Demo emails currently in the inbox: X-Demo-Id -> Gmail message id."""
        typ, data = self.imap.uid("SEARCH", None, "HEADER", "X-Demo-Id", '""')
        uids = data[0].split() if typ == "OK" and data and data[0] else []
        if not uids:
            return {}
        typ, data = self.imap.uid("FETCH", b",".join(uids).decode(),
                                  "(X-GM-MSGID BODY.PEEK[HEADER.FIELDS (X-Demo-Id)])")
        found = {}
        for item in data:
            if not isinstance(item, tuple):
                continue
            header, raw = item
            msgid, uid = _MSGID.search(header), _UID.search(header)
            demo = re.search(rb"X-Demo-Id:\s*(\S+)", raw, re.IGNORECASE)
            if msgid and uid and demo:
                self._uids[msgid.group(1).decode()] = uid.group(1).decode()
                found[demo.group(1).decode()] = msgid.group(1).decode()
        return found

    def delete(self, msgids: list[str]) -> None:
        """Move messages to Gmail's Trash (recoverable for 30 days)."""
        for msgid in msgids:
            uid = self._uids.get(msgid)
            if uid:
                self.imap.uid("STORE", uid, "+X-GM-LABELS", "(\\Trash)")
        self.imap.expunge()

    def append(self, raw: bytes, when: datetime) -> None:
        self.imap.append("INBOX", None, imaplib.Time2Internaldate(when.timestamp()), raw)
