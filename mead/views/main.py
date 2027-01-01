from io import BytesIO
from urllib.parse import urlsplit

from flask import (
    Blueprint,
    abort,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    url_for,
)
from flask_babel import get_locale
from flask_babel import gettext as _
from flask_login import current_user, login_required, login_user, logout_user
from slugify import slugify
from werkzeug.security import check_password_hash, generate_password_hash

from mead.antispam import (
    LOGIN_LIMIT,
    MESSAGE_LIMIT,
    Reason,
    count_blocked,
    find_robot_sign,
    form_token,
    is_trapped,
    limiter,
)
from mead.i18n import get_settings, translate
from mead.letter import letter_for
from mead.models import (
    NEWS_KINDS,
    BoardMember,
    Category,
    ContactMessage,
    Kind,
    PageKey,
    Publication,
    Revision,
    User,
    db,
    local_now,
)
from mead.theme import render_css
from mead.uploads import upload_folder

main = Blueprint("main", __name__)

NEWS_PER_PAGE = 10
HOME_ITEMS = 3
PAST_EVENTS = 20
MINIMUM_PASSWORD_LENGTH = 10


def publication_url(publication, **options):
    if publication.key == PageKey.HOME:
        return url_for("main.home", **options)
    endpoint = "main.page" if publication.kind == Kind.PAGE else "main.post"
    return url_for(endpoint, slug=publication.slug, **options)


def live_publications(*kinds):
    """Return the query of the public publications of some kinds."""
    return Publication.query.join(Revision).filter(
        Revision.is_live, Publication.kind.in_([kind.value for kind in kinds])
    )


def latest_news():
    return live_publications(*NEWS_KINDS).order_by(Publication.number.desc())


def upcoming_events():
    return (
        live_publications(Kind.EVENT)
        .filter(db.func.coalesce(Revision.ends_at, Revision.starts_at) >= local_now())
        .order_by(Revision.starts_at)
    )


def past_events():
    return (
        live_publications(Kind.EVENT)
        .filter(db.func.coalesce(Revision.ends_at, Revision.starts_at) < local_now())
        .order_by(Revision.starts_at.desc())
    )


def page_data(key):
    """Return the structured data that a key page shows below its text."""
    if key == PageKey.HOME:
        settings = get_settings()
        actions = [
            db.session.get(Publication, action_id)
            for action_id in (settings.primary_action_id, settings.secondary_action_id)
            if action_id
        ]
        return {
            "actions": [action for action in actions if action and action.live],
            "news": latest_news().limit(HOME_ITEMS).all(),
            "events": upcoming_events().limit(HOME_ITEMS).all(),
        }
    if key == PageKey.NEWS:
        pagination = latest_news().paginate(
            page=request.args.get("page", 1, type=int), per_page=NEWS_PER_PAGE
        )
        return {"news": pagination.items, "pagination": pagination}
    if key == PageKey.EVENTS:
        return {
            "events": upcoming_events().all(),
            "past_events": past_events().limit(PAST_EVENTS).all(),
        }
    if key == PageKey.DOCUMENTS:
        return {
            "documents": live_publications(Kind.DOCUMENT)
            .order_by(Publication.number.desc())
            .all()
        }
    if key in (PageKey.ABOUT, PageKey.CONTACT):
        return {
            "board": BoardMember.query.order_by(BoardMember.position).all(),
            "form_token": form_token(),
        }
    return {}


def render_publication(publication, revision, **context):
    if publication.kind == Kind.PAGE:
        return render_template(
            "page.html",
            publication=publication,
            revision=revision,
            **page_data(publication.key),
            **context,
        )
    return render_template(
        "post.html", publication=publication, revision=revision, **context
    )


def show_live(publication):
    if not publication or not publication.live:
        abort(404)
    if not current_user.is_authenticated:
        publication.view_count = Publication.view_count + 1
        db.session.commit()
    return render_publication(publication, publication.live)


@main.route("/")
def home():
    if get_settings() is None:
        return redirect(url_for("setup.setup_site"))
    publication = Publication.query.filter_by(key=PageKey.HOME.value).first()
    if publication and publication.live:
        return show_live(publication)
    return render_template("coming_soon.html")


@main.route("/page/<slug>")
def page(slug):
    publication = Publication.query.filter_by(slug=slug, kind=Kind.PAGE.value).first()
    if publication and publication.key == PageKey.HOME:
        return redirect(url_for("main.home"), 301)
    return show_live(publication)


def find_post(slug):
    return Publication.query.filter(
        Publication.slug == slug, Publication.kind != Kind.PAGE.value
    ).first()


@main.route("/post/<slug>")
def post(slug):
    return show_live(find_post(slug))


@main.route("/post/<slug>/pdf")
def post_pdf(slug):
    publication = find_post(slug)
    if not publication or not publication.live:
        abort(404)
    return send_letter(publication, publication.live)


def send_letter(publication, revision):
    """Send the PDF on the letterhead, with a name such as 20270115-03-title-de.pdf."""
    title = slugify(translate(revision.title), max_length=60)
    parts = (publication.number, title, str(get_locale()))
    return send_file(
        BytesIO(letter_for(publication, revision)),
        mimetype="application/pdf",
        download_name=f"{'-'.join(filter(None, parts))}.pdf",
        max_age=0,
    )


@main.route("/category/<slug>")
def category(slug):
    category = Category.query.filter_by(slug=slug).first_or_404()
    publications = (
        live_publications(*(kind for kind in Kind if kind != Kind.PAGE))
        .filter(Revision.category_id == category.id)
        .order_by(Publication.number.desc())
        .all()
    )
    return render_template(
        "category.html", category=category, publications=publications
    )


@main.route("/contact", methods=["POST"])
@limiter.limit(MESSAGE_LIMIT, deduct_when=lambda response: response.status_code == 302)
def send_message():
    publication = Publication.query.filter_by(key=PageKey.CONTACT.value).first_or_404()
    if not publication.live:
        abort(404)
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    message = request.form.get("message", "").strip()
    if not (0 < len(name) <= 200 and "@" in email and 0 < len(message) <= 5000):
        flash(_("Enter your name, a valid email address and a message."), "error")
        return render_publication(publication, publication.live), 400
    if is_trapped(request.form):
        # The robot believes that it succeeded, so it does not adapt.
        count_blocked("contact", Reason.TRAP)
        flash(_("Message sent. We will reply by email."), "success")
        return redirect(publication_url(publication))
    sign = find_robot_sign(request.form.get("form_token", ""), name, email, message)
    if sign:
        reason, text = sign
        count_blocked("contact", reason)
        flash(text, "error")
        return render_publication(publication, publication.live), 400
    db.session.add(ContactMessage(name=name, email=email[:200], message=message))
    db.session.commit()
    flash(_("Message sent. We will reply by email."), "success")
    return redirect(publication_url(publication))


@main.route("/media/<filename>")
def media(filename):
    response = send_from_directory(
        upload_folder(),
        filename,
        max_age=31536000,
        download_name=request.args.get("name"),
    )
    if filename.endswith(".svg"):
        # An SVG can hold a script, and a visitor can open the file directly.
        response.headers["Content-Security-Policy"] = (
            "sandbox; default-src 'none'; style-src 'unsafe-inline'"
        )
    return response


@main.route("/health")
def health():
    """Tell the container host that the site and its database answer."""
    db.session.execute(db.text("SELECT 1"))
    return {"status": "ok"}


@main.route("/theme.css")
def theme():
    settings = get_settings() or abort(404)
    response = make_response(render_css(settings))
    response.mimetype = "text/css"
    response.cache_control.max_age = 31536000
    return response


def is_local_path(target):
    """Tell if a redirect target stays on this site."""
    parts = urlsplit(target.replace("\\", "/"))
    return not parts.scheme and not parts.netloc and target.startswith("/")


@main.route("/login", methods=["GET", "POST"])
@limiter.limit(
    LOGIN_LIMIT,
    methods=["POST"],
    deduct_when=lambda response: response.status_code != 302,
)
def login():
    if request.method == "POST" and is_trapped(request.form):
        count_blocked("login", Reason.TRAP)
        flash(_("The username or the password is wrong. Try again."), "error")
    elif request.method == "POST":
        user = User.query.filter_by(username=request.form.get("username")).first()
        password = request.form.get("password", "")
        if user and check_password_hash(user.password, password) and login_user(user):
            target = request.args.get("next", "")
            return redirect(
                target if is_local_path(target) else url_for("admin.dashboard")
            )
        flash(_("The username or the password is wrong. Try again."), "error")
    return render_template("login.html")


@main.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash(_("You are signed out."), "success")
    return redirect(url_for("main.home"))


@main.route("/admin/account", methods=["GET", "POST"])
@login_required
def account():
    if request.method == "POST":
        new_password = request.form.get("new_password", "")
        if not check_password_hash(
            current_user.password, request.form.get("current_password", "")
        ):
            flash(_("The current password is wrong."), "error")
        elif len(new_password) < MINIMUM_PASSWORD_LENGTH:
            flash(_("Use 10 characters or more."), "error")
        else:
            current_user.password = generate_password_hash(new_password)
            db.session.commit()
            flash(_("Password changed."), "success")
            return redirect(url_for("admin.dashboard"))
    return render_template("admin/account.html")
