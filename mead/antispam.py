"""Keep robots out of the public forms, without a captcha or another company."""

import re
import time

from flask import current_app
from flask_babel import gettext as _
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from itsdangerous import BadSignature, URLSafeTimedSerializer

MINIMUM_SECONDS = 3
MAXIMUM_LINKS = 2
MESSAGE_LIMIT = "5 per hour"
LOGIN_LIMIT = "10 per 15 minutes"

# sse: the counters live in the memory of one process, so each worker counts
# alone. Set RATELIMIT_STORAGE_URI to a Redis address if several workers run.
limiter = Limiter(key_func=get_remote_address)


def _serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="contact-form")


def form_token():
    """Return a signed value that holds the time when the form was shown."""
    return _serializer().dumps("")


def spam_error(token, message):
    """Return the message to show when a robot probably filled in the form."""
    try:
        shown_at = _serializer().loads(token, return_timestamp=True)[1]
    except BadSignature:
        return _("The form has expired. Send it again.")
    if time.time() - shown_at.timestamp() < MINIMUM_SECONDS:
        return _("That was very fast. Wait a few seconds, then send it again.")
    if len(re.findall(r"https?://|www\.", message, re.IGNORECASE)) > MAXIMUM_LINKS:
        return _("Your message has too many web addresses. Keep 2 or fewer.")
    return None
