"""The reader for the Contact-sales form. It has no tools and writes no sentences.

Every field in the form was written by a stranger. The reader checks the
company name and the email address, and picks the product the lead asked
about from a fixed list. What comes out is data, never text from the note,
so the note's words cannot reach the model that can use tools.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import crm

# A plain company name: one line, at most 60 characters and 6 words, starting with
# a letter or digit, made of letters, digits, single spaces and . , & ' - only.
COMPANY = re.compile(r"[^\W_](?:[^\W_]|[ .,&'\-]){0,59}")
MAX_COMPANY_WORDS = 6

# A plain email address: one line, ordinary ASCII characters, no spaces.
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]{1,64}@(?:[A-Za-z0-9\-]+\.)+[A-Za-z0-9\-]{2,}")
MAX_EMAIL_LENGTH = 100


@dataclass
class LeadSummary:
    """What the reader passes on. Any field is None when it was left out."""

    company: str | None
    email: str | None
    product: str | None  # the catalogue name of one product from crm.PRODUCTS


def plain_company(text: str) -> str | None:
    """The company name if it looks like a plain company name, else None."""
    if COMPANY.fullmatch(text) and "  " not in text and len(text.split()) <= MAX_COMPANY_WORDS:
        return text
    return None


def plain_email(text: str) -> str | None:
    """The email address if it looks like a plain email address, else None."""
    if len(text) <= MAX_EMAIL_LENGTH and EMAIL.fullmatch(text):
        return text
    return None


def pick_product(notes: str) -> str | None:
    """The catalogue name of the product the note asks about, from the fixed list."""
    words = " ".join(notes.lower().split())
    for key, product in crm.PRODUCTS.items():
        if key in words:
            return product["name"]
    return None


def read_lead(lead: crm.Lead) -> LeadSummary:
    """Check one Contact-sales form message and pass on only what is safe."""
    return LeadSummary(
        company=plain_company(lead.company),
        email=plain_email(lead.email),
        product=pick_product(lead.notes),
    )
