import io
import re
import time
import zipfile
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from flask_migrate import check, upgrade
from PIL import Image

from mead import create_app
from mead.antispam import (
    find_robot_sign,
    form_token,
    has_blocked_term,
    is_suspicious_email,
)
from mead.models import ContactMessage, Publication, Settings, User, db, local_now
from mead.publications import clean_html, next_number
from mead.theme import color_errors
from mead.views.admin import is_valid_iban
from mead.views.main import is_local_path

LANGUAGES = ("fr", "en", "de")


def texts(title="Titre", **fields):
    data = {f"title_{code}": f"{title} {code}" for code in LANGUAGES}
    data |= {f"content_{code}": f"<p>Texte {code}</p>" for code in LANGUAGES}
    return data | fields


def photo():
    target = io.BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "PhoneBrand"
    Image.new("RGB", (40, 30), "green").save(target, "JPEG", exif=exif)
    target.seek(0)
    return target


def write(client, kind="communique", submit=True, **fields):
    """Write a publication and return its id."""
    data = texts(**fields)
    if submit:
        data["submit"] = ""
    response = client.post(f"/admin/publications/new/{kind}", data=data)
    assert response.status_code == 302
    return int(response.location.split("/")[3])


def approve(client, app, id):
    with app.app_context():
        version = db.session.get(Publication, id).working.version
    return client.post(
        f"/admin/publications/{id}/approve",
        data={"version": version},
        follow_redirects=True,
    )


def publication(app, id):
    return db.session.get(Publication, id)


def test_nothing_is_public_before_approval(app, sign_in):
    id = write(sign_in("writer"), title="Secret")
    visitor = app.test_client()
    with app.app_context():
        slug = publication(app, id).slug
        assert publication(app, id).number is None
    assert visitor.get(f"/post/{slug}").status_code == 404

    approve(sign_in("approver"), app, id)
    page = visitor.get(f"/post/{slug}", headers={"Accept-Language": "de"}).text
    assert "Secret de" in page
    with app.app_context():
        number = publication(app, id).number
    assert number == f"{local_now():%Y%m%d}-01"
    assert f"Mitteilung {number}" in page


def test_numbers_count_up_for_each_month_and_every_kind(app, sign_in):
    writer, approver = sign_in("writer"), sign_in("approver")
    ids = [write(writer, kind) for kind in ("communique", "brief")]
    for id in ids:
        approve(approver, app, id)
    with app.app_context():
        numbers = [publication(app, id).number for id in ids]
        assert [number[-3:] for number in numbers] == ["-01", "-02"]
        publication(app, ids[0]).number = "20310501-01"
        publication(app, ids[1]).number = "20310509-02"
        assert next_number(datetime(2031, 5, 20)) == "20310520-03"
        assert next_number(datetime(2031, 6, 1)) == "20310601-01"


def test_nobody_approves_their_own_text(app, sign_in):
    secretary = sign_in("secretary")
    id = write(secretary)
    approve(secretary, app, id)
    with app.app_context():
        assert publication(app, id).live is None


def test_a_waiting_text_names_who_can_approve(app, sign_in):
    secretary = sign_in("secretary")
    url = f"/admin/publications/{write(secretary)}?lang=en"
    page = secretary.get(url).text
    assert "Waiting for the approval of: approver" in page
    assert "Approve and publish" not in page
    assert "Approve and publish" in sign_in("approver").get(url).text
    with app.app_context():
        User.query.filter_by(username="approver").one().is_active = False
        db.session.commit()
    assert "Nobody can approve this text" in secretary.get(url).text


def test_an_administrator_without_the_right_cannot_write_or_approve(app, sign_in):
    id = write(sign_in("writer"))
    admin = sign_in("admin")
    assert admin.post(f"/admin/publications/{id}/approve").status_code == 403
    assert admin.get("/admin/publications/new/article").status_code == 403
    assert sign_in("writer").get("/admin/settings").status_code == 403
    assert (
        sign_in("writer").post(f"/admin/publications/{id}/approve").status_code == 403
    )


def test_an_incomplete_translation_stays_a_draft(app, sign_in):
    id = write(sign_in("writer"), title_de="")
    with app.app_context():
        working = publication(app, id).working
        assert not working.is_submitted
        assert working.title["fr"] == "Titre fr"


def test_an_empty_editor_counts_as_missing_text(app, sign_in):
    id = write(sign_in("writer"), content_en="<p></p>")
    with app.app_context():
        assert not publication(app, id).working.is_submitted


def test_the_old_text_stays_public_until_the_new_one_is_approved(app, sign_in):
    writer, approver, visitor = (
        sign_in("writer"),
        sign_in("approver"),
        app.test_client(),
    )
    id = write(writer, title="Ancien")
    approve(approver, app, id)
    with app.app_context():
        url = f"/post/{publication(app, id).slug}?lang=fr"
        number = publication(app, id).number

    writer.post(f"/admin/publications/{id}/new-version")
    writer.post(f"/admin/publications/{id}/edit", data=texts("Nouveau", submit=""))
    assert "Ancien fr" in visitor.get(url).text
    approve(approver, app, id)
    assert "Nouveau fr" in visitor.get(url).text
    with app.app_context():
        assert publication(app, id).number == number
        assert len(publication(app, id).revisions) == 1


def test_an_approval_refers_to_the_text_that_was_read(app, sign_in):
    writer, approver = sign_in("writer"), sign_in("approver")
    id = write(writer)
    with app.app_context():
        old_version = publication(app, id).working.version
    writer.post(f"/admin/publications/{id}/edit", data=texts("Autre", submit=""))
    approver.post(f"/admin/publications/{id}/approve", data={"version": old_version})
    with app.app_context():
        assert publication(app, id).live is None


def test_send_back_and_take_offline(app, sign_in):
    writer, approver = sign_in("writer"), sign_in("approver")
    id = write(writer)
    with app.app_context():
        version = publication(app, id).working.version
    approver.post(
        f"/admin/publications/{id}/send-back",
        data={"version": version, "note": "Date ?"},
    )
    assert "Date ?" in writer.get(f"/admin/publications/{id}").text
    writer.post(f"/admin/publications/{id}/submit")
    approve(approver, app, id)
    approver.post(f"/admin/publications/{id}/withdraw")
    writer.post(f"/admin/publications/{id}/delete")
    with app.app_context():
        kept = publication(app, id)
        assert kept.number and not kept.live
        assert app.test_client().get(f"/post/{kept.slug}").status_code == 404
    with app.app_context():
        # The number stays taken, so the next publication gets another one.
        assert next_number(local_now()).endswith("-02")


def test_a_photo_needs_rights_and_loses_its_metadata(app, sign_in, tmp_path):
    writer = sign_in("writer")
    id = write(writer, new_image=(photo(), "a.jpg"))
    with app.app_context():
        working = publication(app, id).working
        assert not working.is_submitted
        prefix, filename = f"image_{working.images[0].id}", working.images[0].filename
    path = tmp_path / "uploads" / filename
    assert not Image.open(path).getexif()

    rights = {f"{prefix}_alt_{code}": "Une fête" for code in LANGUAGES}
    rights |= {f"{prefix}_credit": "Anna, CC BY 4.0", f"{prefix}_consent": "on"}
    writer.post(
        f"/admin/publications/{id}/edit",
        data=texts(submit="", **rights, **{f"{prefix}_ai": "on"}),
    )
    approve(sign_in("approver"), app, id)
    with app.app_context():
        slug = publication(app, id).slug
    page = app.test_client().get(f"/post/{slug}?lang=fr").text
    assert "Image générée par IA" in page and "Anna, CC BY 4.0" in page

    # The file goes only when no version shows it any more.
    writer.post(f"/admin/publications/{id}/new-version")
    with app.app_context():
        image_id = publication(app, id).working.images[0].id
    writer.post(
        f"/admin/publications/{id}/edit",
        data=texts(submit="", **{f"image_{image_id}_delete": "on"}),
    )
    assert path.exists()
    approve(sign_in("approver"), app, id)
    assert not path.exists()


def test_events_and_documents(app, sign_in):
    writer, approver = sign_in("writer"), sign_in("approver")
    start = (local_now() + timedelta(days=3)).strftime("%Y-%m-%dT18:00")
    past = (local_now() - timedelta(days=3)).strftime("%Y-%m-%dT18:00")
    event = {"kind": "event", "location": "Magdeburg"}
    coming = write(writer, title="Fete", starts_at=start, **event)
    write_past = write(writer, title="Passee", starts_at=past, **event)
    no_date = write(writer, title="Sansdate", **event)
    wrong_file = write(
        writer, "document", attachment=(io.BytesIO(b"<html>"), "statuts.pdf")
    )
    document = write(
        writer, "document", attachment=(io.BytesIO(b"%PDF-1.4"), "statuts.pdf")
    )
    with app.app_context():
        assert not publication(app, no_date).working.is_submitted
        assert not publication(app, wrong_file).working.is_submitted
        keys = {page.key: page.id for page in Publication.query if page.key}
    for key in ("events", "documents", "home"):
        writer.post(f"/admin/publications/{keys[key]}/submit")
    for id in (
        coming,
        write_past,
        document,
        *(keys[k] for k in ("events", "documents", "home")),
    ):
        approve(approver, app, id)
    visitor = app.test_client()
    events = visitor.get("/page/events?lang=fr").text
    assert events.index("Fete fr") < events.index("Événements passés")
    assert events.index("Événements passés") < events.index("Passee fr")
    home = visitor.get("/").text
    assert "Fete fr" in home and "Passee fr" not in home
    assert "statuts.pdf" in visitor.get("/page/documents").text


def test_every_page_shows_in_every_language(app, sign_in):
    writer, approver = sign_in("writer"), sign_in("approver")
    with app.app_context():
        pages = [(page.id, page.slug) for page in Publication.query]
        settings = Settings.query.first()
        settings.iban = "DE89370400440532013000"
        db.session.commit()
    for id, _slug in pages:
        writer.post(f"/admin/publications/{id}/submit")
        approve(approver, app, id)
    visitor = app.test_client()
    for _id, slug in pages:
        for code in LANGUAGES:
            response = visitor.get(f"/page/{slug}?lang={code}", follow_redirects=True)
            assert response.status_code == 200
            assert f'<html lang="{code}">' in response.text
    assert "DE89 3704 0044 0532 0130 00" in visitor.get("/page/donate").text


@pytest.mark.parametrize(
    "header, expected",
    [
        ("de-DE,de;q=0.9", "de"),
        ("en-GB", "en"),
        ("fr-CA", "fr"),
        ("es", "fr"),
        ("", "fr"),
    ],
)
def test_the_browser_chooses_the_language(app, header, expected):
    response = app.test_client().get("/", headers={"Accept-Language": header})
    assert f'<html lang="{expected}">' in response.text
    assert "Accept-Language" in response.headers["Vary"]


def test_a_chosen_language_wins_over_the_browser(app):
    visitor = app.test_client()
    visitor.get("/?lang=en")
    page = visitor.get("/", headers={"Accept-Language": "de"}).text
    assert '<html lang="en">' in page


def test_staff_screens_open(app, sign_in):
    id = write(sign_in("writer"))
    with app.app_context():
        for user in User.query:
            user.is_admin = user.can_write = user.can_approve = True
        db.session.commit()
    client = sign_in("admin")
    paths = (
        "", "/settings", "/theme", "/menu", "/board", "/board/new", "/users",
        "/users/new", "/users/1", "/categories", "/tags", "/messages", "/robots", "/account",
        "/publications", "/publications?kind=event&waiting=1", "/publications/new/event",
        "/publications/new/document", f"/publications/{id}",
        f"/publications/{id}/edit", f"/publications/{id}/preview",
    )  # fmt: skip
    for path in paths:
        assert client.get(f"/admin{path}").status_code == 200, path
        assert app.test_client().get(f"/admin{path}").status_code == 302, path


def test_settings_theme_menu_board_and_terms(app, sign_in):
    admin, writer = sign_in("admin"), sign_in("writer")
    data = {"name": "Neuer Name e.V.", "default_language": "de", "iban": "DE00 1234"}
    admin.post("/admin/settings", data=data)
    with app.app_context():
        assert Settings.query.first().name == "Testverein e.V."
    data |= {
        "iban": "de89 3704 0044 0532 0130 00",
        "social_Facebook": "https://fb.me/x",
    }
    admin.post("/admin/settings", data=data)

    colors = {
        "color_text": "#111111",
        "color_background": "#ffffff",
        "color_primary": "#aa0000",
        "color_secondary": "#ffcc00",
    }
    logo = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
    admin.post("/admin/theme", data=colors | {"logo": (io.BytesIO(logo), "logo.svg")})
    admin.post("/admin/theme", data=colors | {"color_primary": "#ffff00"})
    with app.app_context():
        settings = Settings.query.first()
        assert (settings.name, settings.iban) == (
            "Neuer Name e.V.",
            "DE89370400440532013000",
        )
        logo_url = f"/media/{settings.logo}"
    assert "#aa0000" in app.test_client().get("/theme.css").text
    policy = app.test_client().get(logo_url).headers["Content-Security-Policy"]
    assert "sandbox" in policy

    names = {f"name_{code}": "Sport" for code in LANGUAGES}
    assert writer.post("/admin/categories", data=names).status_code == 302
    assert "Sport" in writer.get("/admin/categories").text
    member = {f"role_{code}": "Präsidentin" for code in LANGUAGES} | {"name": "Ada"}
    admin.post("/admin/board/new", data=member)
    assert "Ada" in admin.get("/admin/board").text


def test_the_password_is_required_only_for_a_new_account(sign_in):
    def password_field(path):
        page = sign_in("admin").get(path).text
        return re.search(r'<input id="password".*?>', page, re.DOTALL)[0]

    assert "required" in password_field("/admin/users/new")
    assert "required" not in password_field("/admin/users/1")


def test_a_blocked_account_loses_access(app, sign_in):
    writer = sign_in("writer")
    with app.app_context():
        id = User.query.filter_by(username="writer").one().id
    sign_in("admin").post(
        f"/admin/users/{id}", data={"username": "writer", "email": "w@example.org"}
    )
    assert writer.get("/admin").status_code == 302


@pytest.fixture
def contact_page(app, sign_in):
    """Publish the contact page."""
    with app.app_context():
        id = Publication.query.filter_by(key="contact").one().id
    sign_in("writer").post(f"/admin/publications/{id}/submit")
    approve(sign_in("approver"), app, id)


def message(app, seconds_ago=60, **fields):
    """Return the contact form as a visitor sends it some time after the page."""
    shown_at = time.time() - seconds_ago
    with app.app_context(), patch("itsdangerous.timed.time.time", lambda: shown_at):
        token = form_token()
    data = {"name": "Eve", "email": "eve@example.org", "message": "Bonjour"}
    return data | {"form_token": token} | fields


def test_contact_form(app, contact_page):
    visitor = app.test_client()
    visitor.post("/contact", data=message(app))
    visitor.post("/contact", data=message(app, extra_topic="spam"))
    bad = visitor.post("/contact", data=message(app, email="eve"))
    assert bad.status_code == 400 and "Bonjour" in bad.text
    with app.app_context():
        assert ContactMessage.query.count() == 1


@pytest.mark.parametrize(
    "fields",
    [
        {"seconds_ago": 0},
        {"form_token": ""},
        {"form_token": "forged"},
        {"message": "http://a.ru https://b.ru www.c.ru"},
        {"email": "eve@mailinator.com"},
        {"email": "eve@no-such-domain.invalid"},
    ],
)
def test_a_robot_message_is_refused(app, contact_page, fields):
    response = app.test_client().post("/contact", data=message(app, **fields))
    assert response.status_code == 400
    with app.app_context():
        assert ContactMessage.query.count() == 0


def test_the_contact_page_gives_a_valid_token(app, contact_page):
    page = app.test_client().get("/page/contact").text
    token = re.search(r'name="form_token" value="([^"]+)"', page)[1]
    with app.test_request_context(headers={"Accept-Language": "en"}):
        reason, _text = find_robot_sign(token, "Eve", "eve@example.org", "Hello")
        assert reason == "too_fast"


def test_one_visitor_cannot_flood_the_contact_form(app, contact_page):
    def send(address):
        return app.test_client().post(
            "/contact", data=message(app), environ_base={"REMOTE_ADDR": address}
        )

    assert [send("10.0.0.1").status_code for _ in range(4)] == [302] * 3 + [429]
    assert send("10.0.0.2").status_code == 302


def test_the_login_trap_refuses_a_right_password(app):
    visitor = app.test_client()
    data = {"username": "admin", "password": "a long password", "extra_note": "x"}
    assert visitor.post("/login", data=data).status_code == 200
    assert visitor.get("/admin").status_code == 302


def test_staff_blocks_words_and_reads_the_counts(app, contact_page, sign_in):
    admin = sign_in("admin")
    for text in ("Casino", "@spam.example"):
        admin.post("/admin/robots", data={"text": text})
    with app.app_context():
        assert has_blocked_term("a@b.org", "Best CASINO here")
        assert has_blocked_term("a@mail.spam.example", "Hello")
        assert not has_blocked_term("a@notspam.example", "casinos")
    visitor = app.test_client()
    for _ in range(2):
        visitor.post("/contact", data=message(app, message="casino"))
    page = admin.get("/admin/robots?lang=en").text
    assert "Blocked word or domain" in page and "<td>2</td>" in page


def test_suspicious_emails():
    assert is_suspicious_email("gab.r.ie.lle.alope.z@gmail.com")
    assert not is_suspicious_email("anna.maria.von.muster@gmail.com")


def test_wrong_passwords_are_limited(app, sign_in):
    visitor = app.test_client()
    wrong = {"username": "admin", "password": "wrong"}
    codes = [visitor.post("/login", data=wrong).status_code for _ in range(11)]
    assert codes == [200] * 10 + [429]


def test_first_setup(tmp_path):
    app = create_app(
        {
            "SECRET_KEY": "test",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'new.db'}",
            "WTF_CSRF_ENABLED": False,
            "SESSION_COOKIE_SECURE": False,
        },
        instance_path=str(tmp_path),
    )
    client = app.test_client()
    with app.app_context():
        db.create_all()
    assert client.get("/login").location == "/setup"
    assert client.get("/setup").status_code == 200
    data = {
        "name": "KGSA",
        "default_language": "fr",
        "username": "nasser",
        "email": "n@example.org",
        "password": "a long password",
    }
    assert client.post("/setup", data=data, follow_redirects=True).status_code == 200
    with app.app_context():
        assert Publication.query.count() == 11
        assert not any(page.live for page in Publication.query)
    assert client.post("/setup", data=data | {"name": "Other"}).location == "/"


def test_forms_need_a_csrf_token(app):
    app.config["WTF_CSRF_ENABLED"] = True
    assert app.test_client().post("/login", data={}).status_code == 400


def test_backup(app, sign_in, tmp_path):
    write(sign_in("writer"), new_image=(photo(), "a.jpg"))
    result = app.test_cli_runner().invoke(args=["backup", str(tmp_path / "backup")])
    names = zipfile.ZipFile(result.output.strip()).namelist()
    assert "test.db" in names
    assert any(name.startswith("uploads/") for name in names)


def test_an_update_keeps_the_data(tmp_path):
    """Start from the first structure with data, as a live site does."""
    app = create_app(
        {
            "SECRET_KEY": "test",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'live.db'}",
        },
        instance_path=str(tmp_path),
    )
    with app.app_context():
        upgrade(revision="0001")
        with db.engine.begin() as connection:
            columns = [
                column["name"]
                for column in db.inspect(connection).get_columns("settings")
            ]
            defaults = {
                column.name: column.default.arg
                for column in Settings.__table__.columns
                if column.default and not callable(column.default.arg)
            }
            values = defaults | {
                "name": "Live",
                "description": "{}",
                "social_links": "{}",
                "updated_at": "2027-01-01 00:00:00",
            }
            values = {name: values[name] for name in values if name in columns}
            connection.execute(
                db.text(
                    f"INSERT INTO settings ({', '.join(values)}) "
                    f"VALUES ({', '.join(':' + name for name in values)})"
                ),
                values,
            )
            # A site that `db.create_all()` made has no version yet.
            connection.execute(db.text("DROP TABLE alembic_version"))
    runner = app.test_cli_runner()
    assert runner.invoke(args=["init-db"]).exit_code == 0
    assert "up to date" in runner.invoke(args=["init-db"]).output
    assert len(list((tmp_path / "backups").glob("*.zip"))) == 1
    with app.app_context():
        settings = Settings.query.one()
        assert (settings.name, settings.message_retention_days) == ("Live", 180)
        check()  # the migrations describe the models exactly


def test_old_messages_are_deleted(app):
    with app.app_context():
        for name, days in (("old", 181), ("recent", 179)):
            sent_at = local_now() - timedelta(days=days)
            db.session.add(
                ContactMessage(name=name, email="", message="", created_at=sent_at)
            )
        db.session.commit()
    app.test_cli_runner().invoke(args=["purge-messages"])
    with app.app_context():
        assert ContactMessage.query.one().name == "recent"


def test_a_publication_has_a_pdf_in_each_language(app, sign_in):
    writer = sign_in("writer")
    id = write(writer, title="Avis", new_image=(photo(), "a.jpg"))
    assert writer.get(f"/admin/publications/{id}/pdf").data.startswith(b"%PDF")
    with app.app_context():
        slug = publication(app, id).slug
        image = publication(app, id).working.images[0].id
        settings = Settings.query.one()
        settings.address, settings.iban = "Weg 1\n39104 Ort", "DE89370400440532013000"
        db.session.commit()
    visitor = app.test_client()
    assert visitor.get(f"/post/{slug}/pdf").status_code == 404
    assert visitor.get(f"/admin/publications/{id}/pdf").status_code == 302

    rights = {f"image_{image}_alt_{code}": "Fête" for code in LANGUAGES}
    rights |= {f"image_{image}_credit": "Anna", f"image_{image}_consent": "on"}
    rich = "<h2>A</h2><ol><li>b</li></ol><blockquote>„Ŋɔ“ – €</blockquote>"
    rights |= {f"content_{code}": rich for code in LANGUAGES}
    writer.post(
        f"/admin/publications/{id}/edit", data=texts("Avis", submit="") | rights
    )
    approve(sign_in("approver"), app, id)
    for code in LANGUAGES:
        response = visitor.get(f"/post/{slug}/pdf?lang={code}")
        assert response.data.startswith(b"%PDF")
        assert f"-01-avis-{code}-{code}.pdf" in response.headers["Content-Disposition"]
    assert f"/post/{slug}/pdf?lang=de" in visitor.get(f"/post/{slug}?lang=de").text


def test_the_pdf_survives_a_logo_it_cannot_draw(app, sign_in, tmp_path):
    with app.app_context():
        Settings.query.one().logo = "broken.svg"
        db.session.commit()
    (tmp_path / "uploads").mkdir(exist_ok=True)
    (tmp_path / "uploads" / "broken.svg").write_text("<svg")
    writer = sign_in("writer")
    id = write(writer, "document")
    assert writer.get(f"/admin/publications/{id}/pdf").data.startswith(b"%PDF")


def test_clean_html_removes_scripts():
    html = clean_html(
        '<p onclick="x()">a<script>x()</script></p>'
        '<a href="javascript:x()">b</a><img src=x onerror=x()>'
    )
    assert "<p>a</p>" in html
    assert not any(word in html for word in ("script", "onclick", "onerror", "img"))


def test_small_checks(app):
    with app.test_request_context():
        assert color_errors("#16191c", "#ffffff", "#25613a", "#f2c430") == []
        assert len(color_errors("#999999", "#ffffff", "#f2c430", "#f2c430")) == 2
        assert len(color_errors("red;}", "#ffffff", "#25613a", "#f2c430")) == 1
    assert is_valid_iban("DE89370400440532013000")
    assert not is_valid_iban("DE89370400440532013001")
    assert is_local_path("/admin")
    assert not any(
        is_local_path(path)
        for path in ("//evil.org", "https://evil.org", "/\\evil.org", "")
    )
