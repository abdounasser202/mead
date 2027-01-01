from flask import Flask, redirect, render_template, request, url_for
from flask_babel import Babel, get_locale
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

from mead.antispam import TRAP_FIELDS, Reason, count_blocked, limiter
from mead.cli import (
    MIGRATIONS_FOLDER,
    backup_command,
    init_db_command,
    purge_messages_command,
)
from mead.i18n import get_settings, remember_language, select_language, translate
from mead.models import (
    KIND_LABELS,
    LANGUAGES,
    Kind,
    MenuLocation,
    PageKey,
    Publication,
    Revision,
    User,
    db,
    local_now,
)
from mead.publications import can_review, plain_text
from mead.views.admin import admin
from mead.views.main import main, publication_url
from mead.views.publications import publications
from mead.views.setup import setup

CONTENT_POLICY = (
    "default-src 'self'; img-src 'self' data:; object-src 'none'; "
    "base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)


def site_pages():
    """Return the live pages in menu order."""
    return (
        Publication.query.join(Revision)
        .filter(Publication.kind == Kind.PAGE.value, Revision.is_live)
        .order_by(Publication.menu_position, Publication.id)
        .all()
    )


def create_app(config=None, instance_path=None):
    app = Flask(__name__, instance_path=instance_path)
    app.config.from_object("mead.config.Config")
    app.config.update(config or {})

    proxies = app.config["PROXY_COUNT"]
    if proxies:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxies, x_proto=proxies)

    db.init_app(app)
    limiter.init_app(app)
    # SQLite cannot alter a column, so Alembic copies the table (batch mode).
    Migrate(app, db, directory=MIGRATIONS_FOLDER, render_as_batch=True)
    CSRFProtect(app)
    Babel(app, locale_selector=select_language)

    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = "main.login"
    login_manager.login_message = None

    @login_manager.user_loader
    def load_user(user_id):
        user = db.session.get(User, int(user_id))
        return user if user and user.is_active else None

    app.jinja_env.filters["translate"] = translate
    app.jinja_env.filters["plain_text"] = plain_text
    app.jinja_env.globals.update(
        KIND_LABELS=KIND_LABELS,
        LANGUAGES=LANGUAGES,
        Kind=Kind,
        MenuLocation=MenuLocation,
        PageKey=PageKey,
        TRAP_FIELDS=TRAP_FIELDS,
        can_review=can_review,
        publication_url=publication_url,
    )

    @app.context_processor
    def inject_site():
        """Give every page the settings, the menus and the language."""
        pages = site_pages()
        privacy_pages = [page for page in pages if page.key == PageKey.PRIVACY]
        both = MenuLocation.BOTH
        return {
            "settings": get_settings(),
            "language": str(get_locale()),
            "current_year": local_now().year,
            "privacy_page": next(iter(privacy_pages), None),
            "header_pages": [
                page
                for page in pages
                if page.menu_location in (MenuLocation.HEADER, both)
            ],
            "footer_pages": [
                page
                for page in pages
                if page.menu_location in (MenuLocation.FOOTER, both)
            ],
        }

    app.before_request(remember_language)

    @app.after_request
    def vary_on_language(response):
        """Stop a shared cache from giving one language to every visitor."""
        if request.endpoint != "static":
            response.vary.add("Accept-Language")
        return response

    @app.before_request
    def require_setup():
        """Send every page to the setup form until the site exists."""
        open_endpoints = ("setup.setup_site", "static", "main.health")
        if request.endpoint not in open_endpoints and get_settings() is None:
            return redirect(url_for("setup.setup_site"))
        return None

    @app.after_request
    def add_security_headers(response):
        """Allow files of this site only, so no visitor data reaches a third party."""
        response.headers.setdefault("Content-Security-Policy", CONTENT_POLICY)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.errorhandler(CSRFError)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def show_error(error):
        return render_template("error.html", code=error.code), error.code

    @app.errorhandler(429)
    def refuse_flood(error):
        form_name = "login" if request.endpoint == "main.login" else "contact"
        count_blocked(form_name, Reason.TOO_MANY)
        return show_error(error)

    app.register_blueprint(main)
    app.register_blueprint(admin)
    app.register_blueprint(publications)
    app.register_blueprint(setup)

    app.cli.add_command(init_db_command)
    app.cli.add_command(backup_command)
    app.cli.add_command(purge_messages_command)

    return app
