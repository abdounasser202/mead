"""Language choice, and helpers for content that exists in every language."""

from flask import g, has_request_context, request, session
from flask_babel import get_locale

from mead.models import LANGUAGES, Settings


def get_settings():
    """Return the settings row, or None before the setup. One query per request."""
    if "settings" not in g:
        g.settings = Settings.query.first()
    return g.settings


def default_language():
    settings = get_settings()
    return settings.default_language if settings else "fr"


def select_language():
    """Choose the language: the visitor's explicit choice, then the browser."""
    if not has_request_context():
        return default_language()
    requested = request.args.get("lang")
    if requested in LANGUAGES:
        return requested
    if session.get("language") in LANGUAGES:
        return session["language"]
    return request.accept_languages.best_match(LANGUAGES, default=default_language())


def remember_language():
    """Keep a language that the visitor chose in the language menu."""
    if request.args.get("lang") in LANGUAGES:
        session["language"] = request.args["lang"]


def translate(values, language=None):
    """Return the text for a language, with the default language as fallback."""
    values = values or {}
    language = language or str(get_locale())
    return (
        values.get(language)
        or values.get(default_language())
        or next((text for text in values.values() if text), "")
    )


def translations_from_form(form, name):
    """Read the fields `name_fr`, `name_en` and `name_de` into one dict."""
    return {
        language: form.get(f"{name}_{language}", "").strip() for language in LANGUAGES
    }
