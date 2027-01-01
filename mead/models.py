from datetime import datetime
from enum import Enum
from zoneinfo import ZoneInfo

from flask_babel import lazy_gettext as _l
from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

LANGUAGES = {"fr": "Français", "en": "English", "de": "Deutsch"}
TIMEZONE = ZoneInfo("Europe/Berlin")


def local_now():
    """Return the association's local time, without a timezone, as SQLite stores it."""
    return datetime.now(TIMEZONE).replace(tzinfo=None)


class Kind(str, Enum):
    COMMUNIQUE = "communique"
    ARTICLE = "article"
    BRIEF = "brief"
    EVENT = "event"
    DOCUMENT = "document"
    PAGE = "page"


KIND_LABELS = {
    Kind.COMMUNIQUE: _l("Press release"),
    Kind.ARTICLE: _l("Article"),
    Kind.BRIEF: _l("News brief"),
    Kind.EVENT: _l("Event"),
    Kind.DOCUMENT: _l("Document"),
    Kind.PAGE: _l("Page"),
}
NEWS_KINDS = (Kind.COMMUNIQUE, Kind.ARTICLE, Kind.BRIEF)


class PageKey(str, Enum):
    """Pages that show structured data below their text."""

    HOME = "home"
    ABOUT = "about"
    ACTIVITIES = "activities"
    EVENTS = "events"
    NEWS = "news"
    MEMBERSHIP = "membership"
    DONATE = "donate"
    DOCUMENTS = "documents"
    CONTACT = "contact"
    IMPRINT = "imprint"
    PRIVACY = "privacy"


class MenuLocation(str, Enum):
    NONE = "none"
    HEADER = "header"
    FOOTER = "footer"
    BOTH = "both"


class Settings(db.Model):
    """The single row that holds the identity and the theme of the site."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.JSON, nullable=False, default=dict)
    default_language = db.Column(db.String(2), nullable=False, default="fr")
    updated_at = db.Column(
        db.DateTime, nullable=False, default=local_now, onupdate=local_now
    )

    # theme
    logo = db.Column(db.String(80))
    favicon = db.Column(db.String(80))
    color_text = db.Column(db.String(7), nullable=False, default="#16191c")
    color_background = db.Column(db.String(7), nullable=False, default="#ffffff")
    color_primary = db.Column(db.String(7), nullable=False, default="#1f5a8a")
    color_secondary = db.Column(db.String(7), nullable=False, default="#e0a526")
    heading_font = db.Column(db.String(10), nullable=False, default="sans")
    heading_font_file = db.Column(db.String(80))
    body_font = db.Column(db.String(10), nullable=False, default="sans")
    body_font_file = db.Column(db.String(80))

    # home page buttons
    primary_action_id = db.Column(db.Integer, db.ForeignKey("publication.id"))
    secondary_action_id = db.Column(db.Integer, db.ForeignKey("publication.id"))

    # contact and legal notice
    email = db.Column(db.String(200), nullable=False, default="")
    membership_email = db.Column(db.String(200), nullable=False, default="")
    privacy_email = db.Column(db.String(200), nullable=False, default="")
    phone = db.Column(db.String(50), nullable=False, default="")
    message_retention_days = db.Column(
        db.Integer, nullable=False, default=180, server_default="180"
    )
    address = db.Column(db.Text, nullable=False, default="")
    representatives = db.Column(db.Text, nullable=False, default="")
    register_court = db.Column(db.String(200), nullable=False, default="")
    register_number = db.Column(db.String(50), nullable=False, default="")
    vat_id = db.Column(db.String(50), nullable=False, default="")
    social_links = db.Column(db.JSON, nullable=False, default=dict)

    # donations
    bank_holder = db.Column(db.String(200), nullable=False, default="")
    bank_name = db.Column(db.String(200), nullable=False, default="")
    iban = db.Column(db.String(34), nullable=False, default="")
    bic = db.Column(db.String(11), nullable=False, default="")


class User(UserMixin, db.Model):
    """A staff account. The three rights are independent of each other."""

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    is_admin = db.Column(db.Boolean, nullable=False, default=False)
    can_write = db.Column(db.Boolean, nullable=False, default=False)
    can_approve = db.Column(db.Boolean, nullable=False, default=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.JSON, nullable=False)
    slug = db.Column(db.String(80), unique=True, nullable=False)


class Tag(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.JSON, nullable=False)
    slug = db.Column(db.String(80), unique=True, nullable=False)


revision_tags = db.Table(
    "revision_tags",
    db.Column("tag_id", db.ForeignKey("tag.id"), primary_key=True),
    db.Column("revision_id", db.ForeignKey("revision.id"), primary_key=True),
)


class Publication(db.Model):
    """The identity of a publication: its kind, its number and its address.

    The text lives in `Revision`. A publication has at most two revisions: the
    live one that the public reads, and the working one that waits for approval.
    """

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), nullable=False)
    key = db.Column(db.String(20), unique=True)
    slug = db.Column(db.String(200), unique=True, nullable=False)
    number = db.Column(db.String(12), unique=True)
    published_at = db.Column(db.DateTime)
    view_count = db.Column(db.Integer, nullable=False, default=0)
    menu_location = db.Column(
        db.String(10), nullable=False, default=MenuLocation.NONE.value
    )
    menu_position = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=local_now)

    revisions = db.relationship(
        "Revision", back_populates="publication", cascade="all, delete-orphan"
    )

    @property
    def live(self):
        return next((item for item in self.revisions if item.is_live), None)

    @property
    def working(self):
        return next((item for item in self.revisions if not item.is_live), None)

    @property
    def kind_label(self):
        return KIND_LABELS[Kind(self.kind)]

    @property
    def can_delete_working(self):
        """A numbered publication keeps its last text, and a key page must exist."""
        if not self.working:
            return False
        return bool(self.live) or not (self.number or self.key)


class Revision(db.Model):
    __table_args__ = (db.UniqueConstraint("publication_id", "is_live"),)

    id = db.Column(db.Integer, primary_key=True)
    publication_id = db.Column(
        db.Integer, db.ForeignKey("publication.id"), nullable=False
    )
    is_live = db.Column(db.Boolean, nullable=False, default=False)
    is_submitted = db.Column(db.Boolean, nullable=False, default=False)
    # Grows on each save, so an approval always refers to the text that was read.
    version = db.Column(db.Integer, nullable=False, default=1)

    title = db.Column(db.JSON, nullable=False, default=dict)
    content = db.Column(db.JSON, nullable=False, default=dict)
    external_url = db.Column(db.String(500), nullable=False, default="")
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"))
    starts_at = db.Column(db.DateTime)
    ends_at = db.Column(db.DateTime)
    location = db.Column(db.String(300), nullable=False, default="")
    attachment = db.Column(db.String(80))
    attachment_name = db.Column(db.String(200))

    updated_at = db.Column(db.DateTime, nullable=False, default=local_now)
    updated_by_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    submitted_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    approved_at = db.Column(db.DateTime)
    approved_by_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    review_note = db.Column(db.Text, nullable=False, default="")

    publication = db.relationship("Publication", back_populates="revisions")
    category = db.relationship("Category", backref="revisions")
    tags = db.relationship("Tag", secondary=revision_tags, backref="revisions")
    images = db.relationship(
        "RevisionImage", cascade="all, delete-orphan", order_by="RevisionImage.id"
    )
    updated_by = db.relationship("User", foreign_keys=updated_by_id)
    submitted_by = db.relationship("User", foreign_keys=submitted_by_id)
    approved_by = db.relationship("User", foreign_keys=approved_by_id)


class RevisionImage(db.Model):
    """A photo and the record of the right to use it."""

    id = db.Column(db.Integer, primary_key=True)
    revision_id = db.Column(db.Integer, db.ForeignKey("revision.id"), nullable=False)
    filename = db.Column(db.String(80), nullable=False)
    width = db.Column(db.Integer, nullable=False)
    height = db.Column(db.Integer, nullable=False)
    alt = db.Column(db.JSON, nullable=False, default=dict)
    credit = db.Column(db.String(300), nullable=False, default="")
    is_ai_generated = db.Column(db.Boolean, nullable=False, default=False)
    has_consent = db.Column(db.Boolean, nullable=False, default=False)


class BoardMember(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    role = db.Column(db.JSON, nullable=False, default=dict)
    email = db.Column(db.String(200), nullable=False, default="")
    photo = db.Column(db.String(80))
    position = db.Column(db.Integer, nullable=False, default=0)


class ContactMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    email = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=local_now)


class BlockedTerm(db.Model):
    """A word or an email domain that the contact form refuses."""

    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.String(100), unique=True, nullable=False)


class BlockedCount(db.Model):
    """How many tries a form refused on one day, for one reason."""

    day = db.Column(db.Date, primary_key=True)
    form_name = db.Column(db.String(20), primary_key=True)
    reason = db.Column(db.String(20), primary_key=True)
    count = db.Column(db.Integer, nullable=False)
