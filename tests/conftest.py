import dns.resolver
import pytest
from werkzeug.security import generate_password_hash

from mead import create_app
from mead.models import Settings, User, db
from mead.starter_pages import add_starter_pages

PASSWORD = "a long password"


@pytest.fixture
def app(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.db'}",
            "WTF_CSRF_ENABLED": False,
            "SESSION_COOKIE_SECURE": False,
        },
        instance_path=str(tmp_path),
    )
    with app.app_context():
        db.create_all()
        password = generate_password_hash(PASSWORD)
        users = [
            User(
                username=name, email=f"{name}@example.org", password=password, **rights
            )
            for name, rights in {
                "admin": {"is_admin": True},
                "writer": {"can_write": True},
                "approver": {"can_approve": True},
                "secretary": {"can_write": True, "can_approve": True},
            }.items()
        ]
        settings = Settings(name="Testverein e.V.", description={}, social_links={})
        db.session.add_all([settings, *users])
        db.session.flush()
        add_starter_pages(settings, users[1])
        db.session.commit()
    return app


@pytest.fixture
def sign_in(app):
    """Return a function that gives a browser where one person is signed in."""

    def sign_in(username):
        client = app.test_client()
        response = client.post(
            "/login", data={"username": username, "password": PASSWORD}
        )
        assert response.status_code == 302
        return client

    return sign_in


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Answer the DNS questions of the email check without a network."""

    def resolve(_resolver, _domain, _type="A", **_options):
        raise dns.resolver.NoNameservers

    monkeypatch.setattr(dns.resolver.Resolver, "resolve", resolve)
