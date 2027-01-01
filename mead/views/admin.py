from datetime import timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_babel import gettext as _
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from mead.antispam import REASON_LABELS
from mead.i18n import (
    default_language,
    get_settings,
    translate,
    translations_from_form,
)
from mead.models import (
    LANGUAGES,
    BlockedCount,
    BlockedTerm,
    BoardMember,
    Category,
    ContactMessage,
    Kind,
    MenuLocation,
    Publication,
    Revision,
    Tag,
    User,
    db,
    local_now,
)
from mead.publications import is_web_address, unique_slug
from mead.theme import CUSTOM_FONT, FONT_LABELS, color_errors
from mead.uploads import UploadError, delete_file, save_font, save_image, save_logo
from mead.views.access import requires
from mead.views.main import MINIMUM_PASSWORD_LENGTH

admin = Blueprint("admin", __name__, url_prefix="/admin")

TEXT_SETTINGS = (
    "email", "membership_email", "privacy_email", "phone", "address",
    "representatives", "register_court", "register_number", "vat_id",
    "bank_holder", "bank_name", "bic",
)  # fmt: skip
SOCIAL_NETWORKS = (
    "Facebook", "Instagram", "LinkedIn", "TikTok", "WhatsApp", "YouTube",
)  # fmt: skip
COLOR_SETTINGS = (
    "color_text", "color_background", "color_primary", "color_secondary",
)  # fmt: skip
USER_RIGHTS = ("can_write", "can_approve", "is_admin")
TAXONOMIES = {"categories": Category, "tags": Tag}


@admin.route("")
@login_required
def dashboard():
    waiting = (
        Publication.query.join(Revision)
        .filter(Revision.is_submitted)
        .order_by(Publication.id)
        .all()
    )
    drafts = (
        Publication.query.join(Revision)
        .filter(~Revision.is_live, ~Revision.is_submitted)
        .order_by(Revision.updated_at.desc())
        .limit(20)
        .all()
    )
    return render_template(
        "admin/dashboard.html",
        waiting=waiting,
        drafts=drafts,
        total_views=db.session.query(db.func.sum(Publication.view_count)).scalar() or 0,
        message_count=ContactMessage.query.count(),
    )


def is_valid_iban(iban):
    """Check the two control digits of an IBAN (ISO 13616)."""
    if not (15 <= len(iban) <= 34 and iban.isascii() and iban.isalnum()):
        return False
    if not iban[2:4].isdigit():
        return False
    digits = "".join(str(int(character, 36)) for character in iban[4:] + iban[:4])
    return int(digits) % 97 == 1


@admin.route("/settings", methods=["GET", "POST"])
@requires("is_admin")
def settings():
    site = get_settings()
    if request.method == "POST":
        errors = _save_settings(site, request.form)
        if not errors:
            db.session.commit()
            flash(_("Settings saved."), "success")
            return redirect(url_for("admin.settings"))
        for error in errors:
            flash(error, "error")
    # The form shows what the person typed; the rollback keeps it out of the database.
    page = render_template(
        "admin/settings.html",
        site=site,
        social_networks=SOCIAL_NETWORKS,
        pages=Publication.query.filter_by(kind=Kind.PAGE.value).all(),
    )
    db.session.rollback()
    return page


def _save_settings(site, form):
    errors = []
    with db.session.no_autoflush:
        site.name = form.get("name", "").strip()
        site.description = translations_from_form(form, "description")
        for field in TEXT_SETTINGS:
            setattr(site, field, form.get(field, "").strip())
        site.iban = "".join(form.get("iban", "").split()).upper()
        site.social_links = {
            network: form.get(f"social_{network}", "").strip()
            for network in SOCIAL_NETWORKS
            if form.get(f"social_{network}", "").strip()
        }
        for field in ("primary_action_id", "secondary_action_id"):
            page = db.session.get(Publication, form.get(field, type=int) or 0)
            setattr(site, field, page.id if page else None)
        if form.get("default_language") in LANGUAGES:
            site.default_language = form["default_language"]
    days = form.get("message_retention_days", site.message_retention_days, type=int)
    if 1 <= days <= 3650:
        site.message_retention_days = days
    if not site.name:
        errors.append(_("Add the name of the association."))
    if site.iban and not is_valid_iban(site.iban):
        errors.append(_("The IBAN is not correct. Compare it with the bank document."))
    if not all(is_web_address(link) for link in site.social_links.values()):
        errors.append(_("Start the web address with https://."))
    return errors


@admin.route("/theme", methods=["GET", "POST"])
@requires("is_admin")
def theme():
    site = get_settings()
    if request.method == "POST":
        errors, unused_files = _save_theme(site, request.form, request.files)
        if errors:
            db.session.rollback()
            for error in errors:
                flash(error, "error")
        else:
            db.session.commit()
            flash(_("Theme saved."), "success")
        for filename in unused_files:
            delete_file(filename)
        return redirect(url_for("admin.theme"))
    return render_template(
        "admin/theme.html",
        site=site,
        font_labels=FONT_LABELS,
    )


def _save_theme(site, form, files):
    """Apply the form to the settings.

    Returns:
        The messages to show, and the files to delete: the replaced files after
        a success, the new files after an error.
    """
    colors = {field: form.get(field, "") for field in COLOR_SETTINGS}
    errors = color_errors(*colors.values())
    for field, color in colors.items():
        setattr(site, field, color)

    replaced, added = [], []
    uploads = (
        ("logo", save_logo),
        ("favicon", save_logo),
        ("heading_font_file", save_font),
        ("body_font_file", save_font),
    )
    for field, save in uploads:
        if files.get(field):
            try:
                filename = save(files[field])
            except UploadError as error:
                errors.append(str(error))
                continue
            added.append(filename)
            replaced.append(getattr(site, field))
            setattr(site, field, filename)
        elif f"{field}_delete" in form:
            replaced.append(getattr(site, field))
            setattr(site, field, None)

    for field in ("heading_font", "body_font"):
        if form.get(field) in FONT_LABELS:
            setattr(site, field, form[field])
        if getattr(site, field) == CUSTOM_FONT and not getattr(site, f"{field}_file"):
            errors.append(_("Add the font file (WOFF2), or choose another font."))
    return errors, added if errors else replaced


@admin.route("/menu", methods=["GET", "POST"])
@requires("is_admin")
def menu():
    pages = (
        Publication.query.filter_by(kind=Kind.PAGE.value)
        .order_by(Publication.menu_position, Publication.id)
        .all()
    )
    if request.method == "POST":
        locations = [location.value for location in MenuLocation]
        for page in pages:
            location = request.form.get(f"location_{page.id}")
            if location in locations:
                page.menu_location = location
            page.menu_position = request.form.get(f"position_{page.id}", 0, type=int)
        db.session.commit()
        flash(_("Menu saved."), "success")
        return redirect(url_for("admin.menu"))
    return render_template("admin/menu.html", pages=pages)


@admin.route("/board")
@requires("is_admin")
def board():
    return render_template(
        "admin/board.html",
        members=BoardMember.query.order_by(BoardMember.position).all(),
    )


@admin.route("/board/new", methods=["GET", "POST"])
@admin.route("/board/<int:id>", methods=["GET", "POST"])
@requires("is_admin")
def board_member(id=None):
    member = db.get_or_404(BoardMember, id) if id else BoardMember(name="", role={})
    if request.method == "POST":
        member.name = request.form.get("name", "").strip()
        member.role = translations_from_form(request.form, "role")
        member.email = request.form.get("email", "").strip()
        member.position = request.form.get("position", 0, type=int)
        previous_photo = member.photo
        error = None
        if not member.name or not all(member.role.values()):
            error = _("Add the name, and the function in the 3 languages.")
        elif request.files.get("photo"):
            try:
                member.photo = save_image(request.files["photo"])[0]
            except UploadError as upload_error:
                error = str(upload_error)
        elif "photo_delete" in request.form:
            member.photo = None
        if not error:
            db.session.add(member)
            db.session.commit()
            if previous_photo != member.photo:
                delete_file(previous_photo)
            flash(_("Board member saved."), "success")
            return redirect(url_for("admin.board"))
        flash(error, "error")
    with db.session.no_autoflush:
        page = render_template("admin/board_member.html", member=member)
    db.session.rollback()
    return page


@admin.route("/board/<int:id>/delete", methods=["POST"])
@requires("is_admin")
def delete_board_member(id):
    member = db.get_or_404(BoardMember, id)
    photo = member.photo
    db.session.delete(member)
    db.session.commit()
    delete_file(photo)
    flash(_("Board member deleted."), "success")
    return redirect(url_for("admin.board"))


@admin.route("/users")
@requires("is_admin")
def users():
    return render_template("admin/users.html", users=User.query.all())


@admin.route("/users/new", methods=["GET", "POST"])
@admin.route("/users/<int:id>", methods=["GET", "POST"])
@requires("is_admin")
def user(id=None):
    account = (
        db.get_or_404(User, id)
        if id
        else User(username="", email="", is_active=True, can_write=True)
    )
    if request.method == "POST":
        password = request.form.get("password", "")
        account.username = request.form.get("username", "").strip()
        account.email = request.form.get("email", "").strip()
        for right in (*USER_RIGHTS, "is_active"):
            setattr(account, right, right in request.form)
        # An administrator who locks himself out leaves nobody to repair it.
        if account.id == current_user.id:
            account.is_admin = account.is_active = True
        if password:
            account.password = generate_password_hash(password)
        if not account.username or "@" not in account.email:
            flash(_("Add a username and a valid email address."), "error")
        elif (password or not id) and len(password) < MINIMUM_PASSWORD_LENGTH:
            flash(_("Use 10 characters or more."), "error")
        else:
            try:
                db.session.add(account)
                db.session.commit()
                flash(_("Account saved."), "success")
                return redirect(url_for("admin.users"))
            except IntegrityError:
                db.session.rollback()
                flash(_("This username or email address is already in use."), "error")
                return redirect(request.url)
    with db.session.no_autoflush:
        page = render_template("admin/user.html", account=account)
    db.session.rollback()
    return page


@admin.route("/<any(categories, tags):taxonomy>", methods=["GET", "POST"])
@admin.route("/<any(categories, tags):taxonomy>/<int:id>", methods=["GET", "POST"])
@requires("can_write")
def terms(taxonomy, id=None):
    """List the categories or the tags, and add or rename one of them."""
    model = TAXONOMIES[taxonomy]
    term = db.get_or_404(model, id) if id else None
    if request.method == "POST":
        name = translations_from_form(request.form, "name")
        if all(name.values()):
            if not term:
                term = model(
                    slug=unique_slug(model, translate(name, default_language()))
                )
                db.session.add(term)
            term.name = name
            db.session.commit()
            flash(_("Saved."), "success")
            return redirect(url_for("admin.terms", taxonomy=taxonomy))
        flash(_("Add the name in the 3 languages."), "error")
    return render_template(
        "admin/terms.html", taxonomy=taxonomy, terms=model.query.all(), term=term
    )


@admin.route("/<any(categories, tags):taxonomy>/<int:id>/delete", methods=["POST"])
@requires("can_write")
def delete_term(taxonomy, id):
    term = db.get_or_404(TAXONOMIES[taxonomy], id)
    db.session.delete(term)
    db.session.commit()
    flash(_("Deleted."), "success")
    return redirect(url_for("admin.terms", taxonomy=taxonomy))


@admin.route("/messages")
@requires("is_admin")
def messages():
    return render_template(
        "admin/messages.html",
        messages=ContactMessage.query.order_by(ContactMessage.id.desc()).all(),
    )


@admin.route("/messages/<int:id>/delete", methods=["POST"])
@requires("is_admin")
def delete_message(id):
    db.session.delete(db.get_or_404(ContactMessage, id))
    db.session.commit()
    flash(_("Message deleted."), "success")
    return redirect(url_for("admin.messages"))


@admin.route("/robots", methods=["GET", "POST"])
@requires("is_admin")
def robots():
    """Show what the forms refused, and edit the blocked words and domains."""
    if request.method == "POST":
        text = request.form.get("text", "").strip().lower().lstrip("@")[:100]
        if text and not BlockedTerm.query.filter_by(text=text).first():
            db.session.add(BlockedTerm(text=text))
            db.session.commit()
        flash(_("Saved."), "success")
        return redirect(url_for("admin.robots"))

    today = local_now().date()

    def total_since(days):
        is_recent = BlockedCount.day > today - timedelta(days=days)
        return db.func.sum(db.case((is_recent, BlockedCount.count), else_=0))

    counts = (
        db.session.query(
            BlockedCount.form_name,
            BlockedCount.reason,
            total_since(1).label("today"),
            total_since(7).label("week"),
            total_since(30).label("month"),
        )
        .filter(BlockedCount.day > today - timedelta(days=30))
        .group_by(BlockedCount.form_name, BlockedCount.reason)
        .order_by(db.desc("month"))
        .all()
    )
    return render_template(
        "admin/robots.html",
        counts=counts,
        reason_labels=REASON_LABELS,
        terms=BlockedTerm.query.order_by(BlockedTerm.text).all(),
    )


@admin.route("/robots/<int:id>/delete", methods=["POST"])
@requires("is_admin")
def delete_blocked_term(id):
    db.session.delete(db.get_or_404(BlockedTerm, id))
    db.session.commit()
    flash(_("Deleted."), "success")
    return redirect(url_for("admin.robots"))
