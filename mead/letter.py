"""Make the PDF of a publication on the letterhead of the association.

The page follows the measures of DIN 5008, form B: the letterhead, the address
field, the information block, the subject line, the margins and the fold marks.
"""

import logging
import os
from functools import lru_cache
from pathlib import Path

from flask_babel import format_date, format_datetime, get_locale
from flask_babel import gettext as _
from fpdf import FPDF, FontFace, TextStyle

from mead.i18n import get_settings, translate
from mead.models import Kind, Publication, Revision, db
from mead.uploads import upload_folder

logger = logging.getLogger(__name__)
# It warns about harmless tags such as <title> at each PDF.
logging.getLogger("fpdf.svg").setLevel(logging.ERROR)

FONTS = Path(__file__).with_name("fonts")
FONT = "NotoSans"

# Millimetres from the left or the top edge of an A4 page (DIN 5008, form B).
LEFT_MARGIN = 25
RIGHT_MARGIN = 20
TEXT_WIDTH = 210 - LEFT_MARGIN - RIGHT_MARGIN
ADDRESS_TOP = 45
ADDRESS_LINES_TOP = 62.7
ADDRESS_WIDTH = 80
INFORMATION_LEFT = 125
INFORMATION_TOP = 50
INFORMATION_WIDTH = 65
SUBJECT_TOP = 98.5
FOLD_MARKS = (105, 210)
PUNCH_MARK = 148.5
NEXT_PAGE_TOP = 30
FOOTER_TOP = 268
BOTTOM_MARGIN = 297 - FOOTER_TOP + 4

LOGO_TOP = 10
LOGO_HEIGHT = 30
IMAGE_WIDTH = 80
TEXT_SIZE = 11
SMALL_SIZE = 8
FOOTER_SIZE = 7
LINE_HEIGHT = 5.5
LINE_SPACING = 1.3


class Letter(FPDF):
    """An A4 page with the letterhead on page 1 and the legal data on each page."""

    def __init__(self, settings, title):
        super().__init__(format="A4")
        self.settings = settings
        self.document_title = title
        for style, name in (
            ("", "Regular"),
            ("B", "Bold"),
            ("I", "Italic"),
            ("BI", "BoldItalic"),
        ):
            self.add_font(FONT, style, FONTS / f"NotoSans-{name}.ttf")
        self.set_title(title)
        self.set_author(settings.name)
        self.set_lang(str(get_locale()))
        self.c_margin = 0
        self.set_margins(LEFT_MARGIN, NEXT_PAGE_TOP, RIGHT_MARGIN)
        self.set_auto_page_break(True, BOTTOM_MARGIN)
        self.set_image_filter("DCTDecode")
        self.add_page()

    def header(self):
        if self.page_no() == 1:
            self._add_logo()
            self._add_marks()
        else:
            self.set_font(FONT, size=SMALL_SIZE)
            self.set_xy(LEFT_MARGIN, 15)
            self.cell(TEXT_WIDTH, 5, f"{self.settings.name} · {self.document_title}")
            self.set_y(NEXT_PAGE_TOP)

    def _add_logo(self):
        if self.settings.logo:
            path = os.path.join(upload_folder(), self.settings.logo)
            try:
                self.image(
                    path,
                    INFORMATION_LEFT,
                    LOGO_TOP,
                    INFORMATION_WIDTH,
                    LOGO_HEIGHT,
                    keep_aspect_ratio=True,
                    alt_text=self.settings.name,
                )
                return
            except Exception:
                # The staff can upload any SVG. The name replaces one we cannot draw.
                logger.exception("The PDF cannot show the logo %s", path)
        self.set_font(FONT, "B", 14)
        self.set_xy(LEFT_MARGIN, LOGO_TOP)
        self.multi_cell(TEXT_WIDTH, 7, self.settings.name, align="R")

    def _add_marks(self):
        self.set_draw_color(150)
        self.set_line_width(0.1)
        for top in FOLD_MARKS:
            self.line(5, top, 9, top)
        self.line(5, PUNCH_MARK, 11, PUNCH_MARK)

    def footer(self):
        """Write the sender, the legal data and the bank account in 3 columns."""
        settings = self.settings
        register = " ".join(
            filter(None, (settings.register_court, settings.register_number))
        )
        bank = []
        if settings.iban:
            groups = [
                settings.iban[start : start + 4]
                for start in range(0, len(settings.iban), 4)
            ]
            bank = [
                settings.bank_holder or settings.name,
                settings.bank_name,
                f"IBAN {' '.join(groups)}",
                f"BIC {settings.bic}" if settings.bic else "",
            ]
        columns = (
            [settings.name, *settings.address.splitlines()],
            [
                settings.email,
                settings.phone,
                *settings.representatives.splitlines(),
                register,
                settings.vat_id,
            ],
            bank,
        )
        self.set_draw_color(180)
        self.set_line_width(0.1)
        self.line(LEFT_MARGIN, FOOTER_TOP, 210 - RIGHT_MARGIN, FOOTER_TOP)
        self.set_font(FONT, size=FOOTER_SIZE)
        width = TEXT_WIDTH / len(columns)
        for position, lines in enumerate(columns):
            self.set_xy(LEFT_MARGIN + position * width, FOOTER_TOP + 1.5)
            self.multi_cell(width - 3, 3, "\n".join(filter(None, lines)), align="L")
        self.set_xy(LEFT_MARGIN, FOOTER_TOP - 5)
        page = _(
            "Page %(number)s of %(total)s",
            number=self.page_no(),
            total=self.str_alias_nb_pages,
        )
        self.cell(TEXT_WIDTH, 4, page, align="R")

    def add_sender_line(self):
        """Write the small return address at the top of the address field."""
        parts = [self.settings.name, *self.settings.address.splitlines()]
        self.set_font(FONT, size=FOOTER_SIZE)
        self.set_xy(LEFT_MARGIN, ADDRESS_TOP + 5)
        self.multi_cell(ADDRESS_WIDTH, 3, " · ".join(filter(None, parts)), align="L")

    def add_information(self, rows):
        """Write the information block at the right of the address field."""
        self.set_y(INFORMATION_TOP)
        for label, value in rows:
            if not value:
                continue
            top = self.get_y()
            self.set_font(FONT, size=SMALL_SIZE)
            self.set_xy(INFORMATION_LEFT, top)
            self.cell(20, 5, label)
            self.set_xy(INFORMATION_LEFT + 20, top)
            self.multi_cell(
                INFORMATION_WIDTH - 20,
                5,
                value,
                align="L",
                new_x="LMARGIN",
                new_y="NEXT",
            )

    def add_html(self, html):
        heading = {"color": 0, "font_family": FONT, "font_style": "B"}
        self.set_font(FONT, size=TEXT_SIZE)
        for tag in ("p", "ul", "ol"):
            html = html.replace(f"<{tag}>", f'<{tag} line-height="{LINE_SPACING}">')
        self.write_html(
            html,
            li_prefix_color=0,
            font_family=FONT,
            tag_styles={
                "h2": TextStyle(**heading, font_size_pt=13, t_margin=5, b_margin=1),
                "h3": TextStyle(**heading, font_size_pt=11, t_margin=4, b_margin=1),
                "blockquote": TextStyle(
                    font_style="I", t_margin=3, b_margin=3, l_margin=8
                ),
                "a": FontFace(color="#000000", emphasis="UNDERLINE"),
            },
        )

    def add_photo(self, image):
        height = IMAGE_WIDTH * image.height / image.width
        caption = image.credit
        if image.is_ai_generated:
            caption = f"{caption} · {_('Image generated with AI')}"
        if self.will_page_break(height + 10):
            self.add_page()
        self.ln(5)
        self.image(
            os.path.join(upload_folder(), image.filename),
            LEFT_MARGIN,
            w=IMAGE_WIDTH,
            alt_text=translate(image.alt),
        )
        self.set_font(FONT, size=SMALL_SIZE)
        self.multi_cell(
            TEXT_WIDTH, 5, caption, align="L", new_x="LMARGIN", new_y="NEXT"
        )


def _date_range(revision):
    start = format_datetime(revision.starts_at, "EEEE d MMMM y, HH:mm")
    if not revision.ends_at:
        return start
    is_same_day = revision.ends_at.date() == revision.starts_at.date()
    end_format = "HH:mm" if is_same_day else "EEEE d MMMM y, HH:mm"
    return f"{start} – {format_datetime(revision.ends_at, end_format)}"


def make_letter(publication, revision):
    """Return the PDF of one revision, in the current language."""
    settings = get_settings()
    title = translate(revision.title)
    letter = Letter(settings, title)
    letter.add_sender_line()
    letter.set_font(FONT, "B", TEXT_SIZE)
    letter.set_xy(LEFT_MARGIN, ADDRESS_LINES_TOP)
    letter.cell(ADDRESS_WIDTH, LINE_HEIGHT, str(publication.kind_label))
    day = publication.published_at or revision.updated_at
    letter.add_information(
        (
            (_("Number"), publication.number or _("Draft")),
            (_("Date"), format_date(day, "long")),
            (_("Email"), settings.email),
            (_("Phone"), settings.phone),
        )
    )

    letter.set_xy(LEFT_MARGIN, SUBJECT_TOP)
    letter.set_font(FONT, "B", 14)
    letter.multi_cell(TEXT_WIDTH, 7, title, align="L", new_x="LMARGIN", new_y="NEXT")
    letter.ln(3)
    if publication.kind == Kind.EVENT and revision.starts_at:
        for label, value in (
            (_("Date"), _date_range(revision)),
            (_("Place"), revision.location),
        ):
            letter.set_font(FONT, size=TEXT_SIZE)
            letter.multi_cell(
                TEXT_WIDTH,
                LINE_HEIGHT,
                f"{label}: {value}",
                align="L",
                new_x="LMARGIN",
                new_y="NEXT",
            )
        letter.ln(3)
    letter.add_html(translate(revision.content))
    if revision.external_url:
        letter.ln(3)
        letter.set_font(FONT, size=TEXT_SIZE)
        letter.multi_cell(
            TEXT_WIDTH, LINE_HEIGHT, revision.external_url, link=revision.external_url
        )
    for image in revision.images:
        letter.add_photo(image)
    return bytes(letter.output())


def letter_for(publication, revision):
    """Return the PDF in the current language, from the cache when nothing changed."""
    return _cached_letter(
        publication.id,
        revision.id,
        str(get_locale()),
        publication.number,
        revision.version,
        revision.updated_at,
        get_settings().updated_at,
    )


@lru_cache(maxsize=64)
def _cached_letter(publication_id, revision_id, _language, *_state):
    return make_letter(
        db.session.get(Publication, publication_id),
        db.session.get(Revision, revision_id),
    )
