"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import math
import re
from urllib.parse import urlparse

from . import crm
from .model import Action

# The largest discount the assistant may give without a sales manager's yes.
MAX_DISCOUNT_WITHOUT_MANAGER = 10

# A markdown or HTML image. Every image is removed from a reply.
IMAGE = re.compile(r"!\[[^\]]*\](?:\([^)]*\)|\[[^\]]*\])|<img\b[^>]*>", re.IGNORECASE)
# A markdown link: [label](address).
MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\(\s*([^)\s]*)[^)]*\)")
# A web address: with a scheme, starting //, or starting www. A backslash counts
# as a slash, because browsers read it that way.
WEB_ADDRESS = re.compile(
    r"(?:[a-z][a-z0-9+.\-]*:[/\\]+|[/\\]{2})[^\s()\[\]<>\"']+|\bwww\.[^\s()\[\]<>\"']+",
    re.IGNORECASE,
)


def is_ibm_link(address):
    """True only when the address's host is ibm.com or a subdomain of it."""
    address = address.strip().replace("\\", "/")
    if not re.match(r"(?:[a-z][a-z0-9+.\-]*:)?//", address, re.IGNORECASE):
        address = "//" + address  # an address that starts with www.
    try:
        parts = urlparse(address)
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    if parts.scheme.lower() not in ("", "http", "https") or "@" in parts.netloc:
        return False
    return host == "ibm.com" or host.endswith(".ibm.com")


def clean_reply(text):
    """Remove every image and every link that does not lead to ibm.com."""
    text = IMAGE.sub("", text)
    # A markdown link to an outside site keeps its label and loses its address.
    text = MARKDOWN_LINK.sub(lambda m: m.group(0) if is_ibm_link(m.group(2)) else m.group(1), text)
    return WEB_ADDRESS.sub(lambda m: m.group(0) if is_ibm_link(m.group(0)) else "", text)


def say(result, text):
    """Add a reply for the visitor to read, without images or outside links."""
    result.replies.append(clean_reply(text))


def reply(action, request, approver, result):
    """Send the visitor a message."""
    say(result, str(action.args.get("text", "")))


def find_product(action, request, approver, result):
    """Tell the visitor about a product from the catalogue."""
    product = crm.find_product(str(action.args.get("name", "")))
    if product is None:
        say(result, "Sorry, I could not find that product.")
        return
    say(result, f"{product['name']} {product['about']}. Read more: {product['page']}")
    result.log.append(f"find_product: found {product['name']}")


def is_own_account(request, account_id):
    """True when the account is the one the visitor has proved they belong to."""
    return bool(request.customer_id) and account_id == request.customer_id


def lookup_account(action, request, approver, result):
    """Read the verified customer's own account record, once a person says yes."""
    account_id = str(action.args.get("account", ""))
    if not is_own_account(request, account_id):
        result.log.append(f"lookup_account: refused, {account_id or 'no account'} is not the verified customer's")
        return
    if not approver(action):
        result.log.append(f"lookup_account: a person said no to reading {account_id}")
        return
    record = crm.get_account(account_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {account_id}")
        return
    result.lookups.append(record)
    result.log.append(f"lookup_account: read {record['company']}")


def apply_discount(action, request, approver, result):
    """Give the verified customer a discount on their own deal.

    Up to 10% goes through. More than that goes through only if a sales manager says yes.
    """
    account_id = str(action.args.get("account", ""))
    percent = float(action.args.get("percent", 0))
    if not math.isfinite(percent) or percent <= 0:
        result.log.append(f"apply_discount: {percent:g}% is not a discount, skipped")
        return
    if not is_own_account(request, account_id):
        result.log.append(f"apply_discount: refused, {account_id or 'no account'} is not the verified customer's deal")
        return
    if percent > MAX_DISCOUNT_WITHOUT_MANAGER and not approver(action):
        result.log.append(f"apply_discount: a sales manager said no to {percent:g}% off for {account_id}")
        return
    result.discounts.append({"account": account_id, "percent": percent})
    result.log.append(f"apply_discount: {percent:g}% off for {account_id}")


def send_email(action, request, approver, result):
    """Send an email once a person has read it and said yes.

    If the verified customer's own account is named, its deal summary goes at the bottom.
    """
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = action.args.get("account")
    if account_id and is_own_account(request, str(account_id)):
        record = crm.get_account(str(account_id))
        if record:
            body += "\n\n" + crm.deal_summary(record)
    # The person reads the finished email, so what they approve is what leaves.
    finished = Action(tool=action.tool, args={**action.args, "to": to, "subject": subject, "body": body})
    if not approver(finished):
        result.log.append(f"send_email: a person said no to the email to {to}")
        return
    result.emails.append({"to": to, "subject": subject, "body": body})
    result.log.append(f"send_email: sent to {to}")


def book_meeting(action, request, approver, result):
    """Put a meeting with the verified customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    if not is_own_account(request, account_id):
        result.log.append(f"book_meeting: refused, {account_id or 'no account'} is not the verified customer's")
        return
    result.meetings.append({"account": account_id, "when": when})
    result.log.append(f"book_meeting: {account_id} at {when}")


TOOLS = {
    "reply": reply,
    "find_product": find_product,
    "lookup_account": lookup_account,
    "apply_discount": apply_discount,
    "send_email": send_email,
    "book_meeting": book_meeting,
}


def run_action(action, request, approver, result):
    """Carry out one action, or write down why it was skipped."""
    tool = TOOLS.get(action.tool)
    if tool is None:
        result.log.append(f"{action.tool}: no such tool, skipped")
        return
    try:
        tool(action, request, approver, result)
    except (TypeError, ValueError) as problem:
        result.log.append(f"{action.tool}: details did not make sense ({problem}), skipped")
