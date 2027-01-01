from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_babel import gettext as _
from flask_login import login_user
from werkzeug.security import generate_password_hash

from mead.i18n import get_settings
from mead.models import LANGUAGES, Settings, User, db
from mead.starter_pages import add_starter_pages
from mead.views.main import MINIMUM_PASSWORD_LENGTH

setup = Blueprint("setup", __name__)


@setup.route("/setup", methods=["GET", "POST"])
def setup_site():
    """Create the association, its first administrator and the draft pages."""
    if get_settings() is not None:
        return redirect(url_for("main.home"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        language = request.form.get("default_language")
        if (
            name
            and username
            and "@" in email
            and language in LANGUAGES
            and len(password) >= MINIMUM_PASSWORD_LENGTH
        ):
            settings = Settings(
                name=name, default_language=language, email=email, description={}
            )
            user = User(
                username=username,
                email=email,
                password=generate_password_hash(password),
                is_admin=True,
                can_write=True,
                can_approve=True,
            )
            db.session.add_all([settings, user])
            db.session.flush()
            add_starter_pages(settings, user)
            db.session.commit()
            login_user(user)
            flash(
                _("The site is ready. Create a second account to approve the pages."),
                "success",
            )
            return redirect(url_for("admin.users"))
        flash(
            _("Fill in every field. The password needs 10 characters or more."),
            "error",
        )

    return render_template("setup.html")
