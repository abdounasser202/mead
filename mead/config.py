import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{os.environ.get('DB_NAME', 'blog.db')}"
    MAX_CONTENT_LENGTH = 20 * 1024 * 1024
    # Production runs on HTTPS. Debug mode runs on plain HTTP.
    SESSION_COOKIE_SECURE = os.environ.get(
        "SESSION_COOKIE_SECURE", "1"
    ) == "1" and os.environ.get("FLASK_DEBUG", "0") in ("", "0", "false")
    SESSION_COOKIE_SAMESITE = "Lax"
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    # Behind a proxy, every visitor has the proxy's address without this.
    PROXY_COUNT = int(os.environ.get("PROXY_COUNT", "0"))
