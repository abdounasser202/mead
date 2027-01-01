"""The life of a publication: write, submit, approve, withdraw."""

import re
from datetime import datetime
from html import unescape

import nh3
from flask_babel import gettext as _
from slugify import slugify

from mead.i18n import default_language, translate, translations_from_form
from mead.models import (
    LANGUAGES,
    Category,
    Kind,
    Publication,
    Revision,
    RevisionImage,
    Tag,
    User,
    db,
    local_now,
)
from mead.uploads import UploadError, delete_file, save_document, save_image

ALLOWED_TAGS = {
    "p", "br", "strong", "em", "u", "s", "a", "ul", "ol", "li", "h2", "h3",
    "blockquote",
}  # fmt: skip
COPIED_FIELDS = (
    "title", "content", "external_url", "category_id", "starts_at", "ends_at",
    "location", "attachment", "attachment_name",
)  # fmt: skip
COPIED_IMAGE_FIELDS = (
    "filename", "width", "height", "alt", "credit", "is_ai_generated", "has_consent",
)  # fmt: skip


class WorkflowError(Exception):
    """The step is not allowed now. The message is safe to show."""


def clean_html(html):
    """Keep only the markup that the editor produces."""
    return nh3.clean(
        html,
        tags=ALLOWED_TAGS,
        attributes={"a": {"href"}},
        url_schemes={"http", "https", "mailto", "tel"},
    )


def plain_text(html):
    """Return the words only, without the tags and the lines to fill in."""
    return " ".join(unescape(re.sub(r"<[^>]+>|_{3,}", " ", html or "")).split())


def is_web_address(url):
    return url.startswith(("https://", "http://"))


def unique_slug(model, text, current=None, fallback="item"):
    """Return a free slug for `model`. `current` is the row that may keep its own."""
    base = slugify(text, max_length=60) or fallback
    slug, suffix = base, 2
    while True:
        owner = model.query.filter_by(slug=slug).first()
        if owner is None or owner is current:
            return slug
        slug, suffix = f"{base}-{suffix}", suffix + 1


def create_publication(kind, user):
    publication = Publication(kind=kind.value, slug="")
    publication.revisions.append(Revision(updated_by_id=user.id, title={}, content={}))
    return publication


def start_new_version(publication, user):
    """Copy the live text into a draft, so the public text stays until approval."""
    if publication.working:
        return
    live = publication.live
    draft = Revision(
        updated_by_id=user.id,
        tags=list(live.tags),
        **{field: getattr(live, field) for field in COPIED_FIELDS},
    )
    draft.images = [
        RevisionImage(**{field: getattr(image, field) for field in COPIED_IMAGE_FIELDS})
        for image in live.images
    ]
    publication.revisions.append(draft)
    db.session.commit()


def _parse_datetime(value):
    try:
        return datetime.fromisoformat(value).replace(tzinfo=None)
    except ValueError:
        return None


def _read_image_fields(image, form, prefix):
    image.alt = translations_from_form(form, f"{prefix}_alt")
    image.credit = form.get(f"{prefix}_credit", "").strip()
    image.is_ai_generated = f"{prefix}_ai" in form
    image.has_consent = f"{prefix}_consent" in form


def save_working(publication, form, files, user):
    """Store the form in the working revision, which becomes a draft again.

    sse: the last save wins when two writers edit the same draft; add a check
    on `version` if that happens.

    Returns:
        The messages for the files that were refused. The text is always saved.
    """
    revision = publication.working
    errors = []
    unused_files = []

    revision.title = translations_from_form(form, "title")
    revision.content = {
        language: clean_html(html)
        for language, html in translations_from_form(form, "content").items()
    }
    revision.external_url = form.get("external_url", "").strip()
    revision.category = db.session.get(Category, form.get("category_id", type=int) or 0)
    revision.tags = Tag.query.filter(Tag.id.in_(form.getlist("tags", type=int))).all()
    if publication.kind == Kind.EVENT:
        revision.starts_at = _parse_datetime(form.get("starts_at", ""))
        revision.ends_at = _parse_datetime(form.get("ends_at", ""))
        revision.location = form.get("location", "").strip()

    for image in list(revision.images):
        if f"image_{image.id}_delete" in form:
            unused_files.append(image.filename)
            revision.images.remove(image)
        else:
            _read_image_fields(image, form, f"image_{image.id}")

    new_image = files.get("new_image")
    if new_image:
        try:
            filename, width, height = save_image(new_image)
            image = RevisionImage(filename=filename, width=width, height=height)
            _read_image_fields(image, form, "new_image")
            revision.images.append(image)
        except UploadError as error:
            errors.append(str(error))

    attachment = files.get("attachment")
    if attachment and publication.kind == Kind.DOCUMENT:
        try:
            filename = save_document(attachment)
            unused_files.append(revision.attachment)
            revision.attachment = filename
            revision.attachment_name = attachment.filename[-200:]
        except UploadError as error:
            errors.append(str(error))
    elif "attachment_delete" in form:
        unused_files.append(revision.attachment)
        revision.attachment = revision.attachment_name = None

    revision.is_submitted = False
    revision.version = (revision.version or 0) + 1
    revision.updated_at = local_now()
    revision.updated_by_id = user.id
    # The address is fixed on the day the public first sees it.
    if not publication.number:
        with db.session.no_autoflush:
            publication.slug = unique_slug(
                Publication,
                translate(revision.title, default_language()),
                publication,
                publication.kind,
            )
    db.session.add(publication)
    db.session.commit()
    _delete_unused_files(unused_files)
    return errors


def missing_items(revision):
    """Return one message for each thing that blocks the approval request."""
    missing = []
    for language, language_name in LANGUAGES.items():
        if not revision.title.get(language):
            missing.append(_("Add the title in %(language)s.", language=language_name))
        if not plain_text(revision.content.get(language)):
            missing.append(_("Add the text in %(language)s.", language=language_name))
    if revision.external_url and not is_web_address(revision.external_url):
        missing.append(_("Start the web address with https://."))
    if revision.publication.kind == Kind.EVENT:
        if not revision.starts_at:
            missing.append(_("Add the date and the start time of the event."))
        elif revision.ends_at and revision.ends_at < revision.starts_at:
            missing.append(_("The event ends before it starts. Correct the end time."))
        if not revision.location:
            missing.append(_("Add the place of the event."))
    for position, image in enumerate(revision.images, start=1):
        if not all(image.alt.get(language) for language in LANGUAGES):
            missing.append(
                _("Describe image %(number)s in the 3 languages.", number=position)
            )
        if not image.credit:
            missing.append(
                _(
                    "Add the author and the licence of image %(number)s.",
                    number=position,
                )
            )
        if not image.has_consent:
            missing.append(
                _(
                    "Confirm that the people on image %(number)s agreed.",
                    number=position,
                )
            )
    return missing


def submit(publication, user):
    revision = publication.working
    if missing_items(revision):
        raise WorkflowError(_("The publication is not complete."))
    revision.is_submitted = True
    revision.submitted_by_id = user.id
    revision.review_note = ""
    db.session.commit()


def can_review(revision, user):
    """Tell if this person may approve: never their own text."""
    return bool(
        revision
        and revision.is_submitted
        and user.can_approve
        and user.id not in (revision.submitted_by_id, revision.updated_by_id)
    )


def possible_reviewers(revision):
    """Return the active people who may approve this text."""
    people = User.query.filter_by(is_active=True).order_by(User.username)
    return [person for person in people if can_review(revision, person)]


def _check_review(publication, user, version):
    revision = publication.working
    if not can_review(revision, user):
        raise WorkflowError(
            _("You cannot approve this text. Another person must read it.")
        )
    if revision.version != version:
        raise WorkflowError(
            _("The text changed after you opened it. Read it again, then decide.")
        )
    return revision


def next_number(day):
    """Return the number of a publication: its date, then its rank in the month.

    The third publication of January 2027, on the 15th, gets 20270115-03. A
    numbered publication is never deleted, so the count never goes back.
    """
    month = day.strftime("%Y%m")
    used = Publication.query.filter(Publication.number.startswith(month)).count()
    return f"{day:%Y%m%d}-{used + 1:02d}"


def approve(publication, user, version):
    """Make the working revision public and give the publication its number."""
    revision = _check_review(publication, user, version)
    previous = publication.live
    unused_files = _filenames(previous)
    if previous:
        publication.revisions.remove(previous)
        db.session.flush()
    revision.is_live = True
    revision.is_submitted = False
    revision.approved_by_id = user.id
    revision.approved_at = local_now()
    if not publication.number:
        publication.published_at = revision.approved_at
        publication.number = next_number(revision.approved_at)
    db.session.commit()
    _delete_unused_files(unused_files)


def send_back(publication, user, version, note):
    revision = _check_review(publication, user, version)
    if not note:
        raise WorkflowError(_("Write what the author must change."))
    revision.is_submitted = False
    revision.review_note = note
    db.session.commit()


def withdraw(publication):
    """Take a publication offline. It keeps its number and its last text."""
    live = publication.live
    if not live:
        return
    unused_files = []
    if publication.working:
        unused_files = _filenames(live)
        publication.revisions.remove(live)
    else:
        live.is_live = False
    db.session.commit()
    _delete_unused_files(unused_files)


def delete_working(publication):
    """Delete the draft, and the publication too when it was never public."""
    if not publication.can_delete_working:
        raise WorkflowError(_("This publication cannot be deleted."))
    unused_files = _filenames(publication.working)
    if publication.live:
        publication.revisions.remove(publication.working)
    else:
        db.session.delete(publication)
    db.session.commit()
    _delete_unused_files(unused_files)


def _filenames(revision):
    if not revision:
        return []
    return [revision.attachment, *(image.filename for image in revision.images)]


def _delete_unused_files(filenames):
    """Delete files that no revision shows, so a removed photo is really gone."""
    for filename in filter(None, filenames):
        in_use = (
            RevisionImage.query.filter_by(filename=filename).first()
            or Revision.query.filter_by(attachment=filename).first()
        )
        if not in_use:
            delete_file(filename)
