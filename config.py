"""Configuration settings for the PET HUB Flask application.

Separates shared base settings from development and production settings so
sensitive production options (like DEBUG=False and secure cookies) stay safe.
"""

import os
import tempfile
from datetime import timedelta

# Absolute path to the project root folder (d:\Pet_Hub)
BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def resolve_database_path():
    """Return the SQLite file path that works on this host.

    Order: DATABASE_PATH env var, then a writable temp file on Vercel, then
    the normal database/ folder for local machines.
    """
    env_path = os.environ.get("DATABASE_PATH")
    if env_path:
        return env_path

    # Vercel Functions have a read-only filesystem except for /tmp.
    if os.environ.get("VERCEL"):
        return os.path.join(tempfile.gettempdir(), "pet_hub.db")

    return os.path.join(BASE_DIR, "database", "pet_hub.db")


class Config:
    """Shared default settings inherited by all environments."""

    # SQLite database file: writable path for the current host
    DATABASE_PATH = resolve_database_path()
    # True when the database lives on a temporary disk (serverless hosting)
    DATABASE_IS_TEMPORARY = bool(os.environ.get("VERCEL")) and not os.environ.get(
        "DATABASE_PATH"
    )

    # Safe session cookie settings
    SESSION_COOKIE_NAME = "pet_hub_session"
    SESSION_COOKIE_HTTPONLY = True  # Prevents JavaScript from reading the session cookie
    SESSION_COOKIE_SAMESITE = "Lax"  # Helps protect against CSRF
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    # CSRF protection setting (used by Flask-WTF in upcoming form stages)
    WTF_CSRF_ENABLED = True


class DevelopmentConfig(Config):
    """Settings used during local development and testing."""

    DEBUG = True
    TESTING = False
    # Fallback key only for local development; never use this in production
    SECRET_KEY = os.environ.get("SECRET_KEY", "pet-hub-dev-only-secret-key")
    SESSION_COOKIE_SECURE = False  # Allows cookies over http://localhost


class ProductionConfig(Config):
    """Settings used when deploying PET HUB to a live HTTPS server."""

    DEBUG = False
    TESTING = False
    # In production, SECRET_KEY must come from an environment variable
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SESSION_COOKIE_SECURE = True  # Requires HTTPS for session cookies


# Helper mapping so app.py can select a configuration by name
config_by_name = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
}
