"""Turn the theme settings into CSS, and refuse colours that are hard to read."""

import re

from flask import url_for
from flask_babel import gettext as _
from flask_babel import lazy_gettext as _l

MINIMUM_CONTRAST = 4.5  # WCAG 2.2 AA, normal text
MUTED_TEXT_SHARE = 0.6  # the same value as --ink-muted in base.css

CUSTOM_FONT = "custom"
FONT_STACKS = {
    "sans": 'system-ui, -apple-system, "Segoe UI", Roboto, Ubuntu, sans-serif',
    "serif": 'Georgia, "Iowan Old Style", "Times New Roman", serif',
    "rounded": 'ui-rounded, "Hiragino Maru Gothic ProN", Nunito, system-ui, sans-serif',
}
FONT_LABELS = {
    "sans": _l("Simple"),
    "serif": _l("Classic"),
    "rounded": _l("Rounded"),
    CUSTOM_FONT: _l("My font file"),
}


def _channels(color):
    return [int(color[index : index + 2], 16) for index in (1, 3, 5)]


def _luminance(channels):
    linear = [
        value / 255 / 12.92
        if value / 255 <= 0.04045
        else ((value / 255 + 0.055) / 1.055) ** 2.4
        for value in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(first, second):
    """Return the WCAG contrast ratio of two lists of channels."""
    light, dark = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def color_errors(text, background, primary, secondary):
    """Return one message for each colour that the site cannot use."""
    colors = (text, background, primary, secondary)
    if not all(re.fullmatch(r"#[0-9a-fA-F]{6}", color) for color in colors):
        return [_("Choose each colour with the colour picker.")]
    paper = _channels(background)
    muted = [
        ink * MUTED_TEXT_SHARE + ground * (1 - MUTED_TEXT_SHARE)
        for ink, ground in zip(_channels(text), paper)
    ]
    errors = []
    if contrast(muted, paper) < MINIMUM_CONTRAST:
        errors.append(
            _("The text is hard to read on this background. Choose a darker text.")
        )
    if contrast(_channels(primary), paper) < MINIMUM_CONTRAST:
        errors.append(
            _(
                "The main colour is hard to read on this background. "
                "Choose a darker main colour."
            )
        )
    return errors


def render_css(settings):
    faces = []

    def font_stack(role, choice, filename):
        if choice != CUSTOM_FONT or not filename:
            return FONT_STACKS.get(choice, FONT_STACKS["sans"])
        source = url_for("main.media", filename=filename)
        faces.append(
            f'@font-face {{ font-family: "{role}"; src: url("{source}") '
            'format("woff2"); font-weight: 100 900; font-display: swap; }'
        )
        return f'"{role}", {FONT_STACKS["sans"]}'

    body = font_stack("site-body", settings.body_font, settings.body_font_file)
    heading = font_stack(
        "site-heading", settings.heading_font, settings.heading_font_file
    )
    return "\n".join(
        [
            *faces,
            ":root {",
            f"  --ink: {settings.color_text};",
            f"  --paper: {settings.color_background};",
            f"  --accent: {settings.color_primary};",
            f"  --accent-hover: color-mix(in srgb, {settings.color_primary} 85%, black);",
            f"  --secondary: {settings.color_secondary};",
            f"  --sans: {body};",
            f"  --heading: {heading};",
            "}",
        ]
    )
