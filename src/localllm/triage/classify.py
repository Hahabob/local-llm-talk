"""Decide what an email is, using the local model."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, field_validator

from localllm.llm import ask_json

BODY_LIMIT = 2000
SUMMARY_LIMIT = 120


NEEDS_REPLY_LABEL = "AI/Needs Reply"


class Category(StrEnum):
    BILLS = "Bills"
    WORK = "Work"
    NEWSLETTERS = "Newsletters & Promos"
    NOTIFICATIONS = "Notifications"
    PERSONAL = "Personal"
    OTHER = "Other"


CATEGORY_GUIDE = {
    Category.BILLS: "invoices, receipts, payment requests, bank or utility statements",
    Category.WORK: "anything job-related: colleagues, clients, customers, partners, recruiters, job alerts",
    Category.NEWSLETTERS: "newsletters, marketing, sales, promotions",
    Category.NOTIFICATIONS: "automatic alerts: deliveries, security codes, app notifications, calendar",
    Category.PERSONAL: "friends and family, personal plans",
    Category.OTHER: "anything that fits none of the above",
}

SYSTEM = (
    "You sort a person's email inbox. Emails may be in Hebrew or English.\n"
    "Pick exactly one topic category:\n"
    + "\n".join(f"- {c.value}: {why}" for c, why in CATEGORY_GUIDE.items())
    + "\nSeparately, set needs_reply: true only if a real person is asking me something or waiting for my "
    "answer (automatic emails never need a reply). Then write a one-line summary "
    "(max 120 characters) in the email's own language."
)


@dataclass
class EmailMsg:
    uid: str
    sender: str
    subject: str
    date: datetime
    body: str


class TriageResult(BaseModel):
    category: Category
    needs_reply: bool
    summary: str

    @field_validator("summary")
    @classmethod
    def _shorten(cls, value: str) -> str:
        return value.strip()[:SUMMARY_LIMIT]


FALLBACK = TriageResult(category=Category.OTHER, needs_reply=False, summary="(could not classify)")


def classify_email(msg: EmailMsg) -> TriageResult:
    body = msg.body[:BODY_LIMIT] if msg.body.strip() else "(no text body)"
    prompt = f"From: {msg.sender}\nSubject: {msg.subject}\nDate: {msg.date:%Y-%m-%d}\n\n{body}"
    try:
        return ask_json(prompt, TriageResult, system=SYSTEM)
    except ValueError:
        return FALLBACK


def labels_for(result: TriageResult) -> list[str]:
    """The topic label, plus AI/Needs Reply when someone is waiting for an answer."""
    return [f"AI/{result.category.value}"] + ([NEEDS_REPLY_LABEL] if result.needs_reply else [])
