"""Keep robots out of the public forms, without a captcha or another company.

No IP address goes to the database, and only the trap fields refuse in silence.
A person who meets another layer sees why, and keeps the text.
"""

import re
import time
from enum import Enum
from functools import lru_cache
from pathlib import Path

from email_validator import EmailNotValidError, validate_email
from flask import current_app
from flask_babel import gettext as _
from flask_babel import lazy_gettext as _l
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from itsdangerous import BadSignature, URLSafeTimedSerializer

from mead.models import BlockedCount, BlockedTerm, db, local_now

# Names that no browser fills in by itself.
TRAP_FIELDS = ("extra_topic", "extra_note")
MINIMUM_SECONDS = 3
MAXIMUM_LINKS = 2
DNS_TIMEOUT_SECONDS = 5
MESSAGE_LIMIT = "3 per hour; 20 per day"
LOGIN_LIMIT = "10 per 15 minutes"

# sse: the counters live in the memory of one process, so each worker counts
# alone. Set RATELIMIT_STORAGE_URI to a Redis address if several workers run.
limiter = Limiter(key_func=get_remote_address)


class Reason(str, Enum):
    TRAP = "trap"
    TOO_FAST = "too_fast"
    BAD_TOKEN = "bad_token"
    EMAIL = "email"
    LINKS = "links"
    BLOCKED_TERM = "blocked_term"
    TOO_MANY = "too_many"


REASON_LABELS = {
    Reason.TRAP: _l("Trap field filled in"),
    Reason.TOO_FAST: _l("Sent too fast"),
    Reason.BAD_TOKEN: _l("Form not opened first"),
    Reason.EMAIL: _l("False or disposable email address"),
    Reason.LINKS: _l("Too many web addresses"),
    Reason.BLOCKED_TERM: _l("Blocked word or domain"),
    Reason.TOO_MANY: _l("Too many tries"),
}


def _serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="contact-form")


def form_token():
    """Return a signed value that holds the time when the form was shown."""
    return _serializer().dumps("")


def is_trapped(form):
    """Tell if a field that people cannot see was filled in."""
    return any(form.get(field, "").strip() for field in TRAP_FIELDS)


def count_blocked(form_name, reason):
    """Add one to the count of the day. It holds no data about the sender."""
    key = {"day": local_now().date(), "form_name": form_name, "reason": reason.value}
    row = db.session.get(BlockedCount, key)
    if row:
        row.count = BlockedCount.count + 1
    else:
        db.session.add(BlockedCount(**key, count=1))
    db.session.commit()


@lru_cache(maxsize=1)
def _disposable_domains():
    path = Path(__file__).with_name("disposable_domains.conf")
    return frozenset(path.read_text(encoding="utf-8").split())


def is_suspicious_email(email):
    """Tell if an address is disposable, or cut by dots such as g.ab.r.iel@..."""
    local_part, _separator, domain = email.lower().rpartition("@")
    if domain in _disposable_domains():
        return True
    parts = local_part.split(".")
    short_parts = sum(len(part) <= 2 for part in parts)
    return len(parts) >= 4 and short_parts >= len(parts) / 2


def has_blocked_term(email, text):
    """Look for the staff's blocked words in the text, and domains in the address."""
    domain = email.lower().rpartition("@")[2]
    for term in (item.text for item in BlockedTerm.query):
        if domain == term or domain.endswith(f".{term}"):
            return True
        if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text, re.IGNORECASE):
            return True
    return False


def find_robot_sign(token, name, email, message):
    """Check a contact message, the cheapest check first.

    Returns:
        The reason and the message to show, or None when a person wrote it.
    """
    try:
        shown_at = _serializer().loads(token, return_timestamp=True)[1]
    except BadSignature:
        return Reason.BAD_TOKEN, _("The form has expired. Send it again.")
    if time.time() - shown_at.timestamp() < MINIMUM_SECONDS:
        return Reason.TOO_FAST, _(
            "That was very fast. Wait a few seconds, then send it again."
        )
    if len(re.findall(r"https?://|www\.", message, re.IGNORECASE)) > MAXIMUM_LINKS:
        return Reason.LINKS, _(
            "Your message has too many web addresses. Keep 2 or fewer."
        )
    if has_blocked_term(email, f"{name}\n{message}"):
        return Reason.BLOCKED_TERM, _(
            "We cannot accept this message here. Write to us by email."
        )
    if is_suspicious_email(email):
        return Reason.EMAIL, _("Use your usual email address, so we can reply.")
    try:
        # Asks the DNS if the domain can receive email. A DNS failure lets it pass.
        validate_email(email, check_deliverability=True, timeout=DNS_TIMEOUT_SECONDS)
    except EmailNotValidError:
        return Reason.EMAIL, _("This email address does not work. Check the spelling.")
    return None
