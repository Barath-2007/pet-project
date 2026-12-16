"""Main entry point for the PET HUB Flask web application."""

import os
from flask import Flask
from config import config_by_name
from database import db
from routes import register_routes


def create_app(config_name=None, test_config=None):
    """Create and configure the Flask application instance.

    Args:
        config_name: 'development' or 'production'. Defaults to FLASK_ENV,
            otherwise production for imported WSGI apps and development when run
            directly as a local script.
    """
    if config_name is None:
        config_name = os.environ.get("FLASK_ENV")
        if config_name is None:
            config_name = (
                "production"
                if os.environ.get("VERCEL") or __name__ != "__main__"
                else "development"
            )
        config_name = config_name.lower()

    if config_name not in config_by_name:
        raise ValueError(f"Unknown configuration: {config_name}")

    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )
    app.config.from_object(config_by_name[config_name])
    if test_config:
        app.config.update(test_config)

    # Guard against running production without a real SECRET_KEY
    if config_name == "production" and not app.config.get("SECRET_KEY"):
        raise RuntimeError(
            "SECRET_KEY environment variable must be set in production mode."
        )

    # Initialize SQLite database foundation and request teardown
    db.init_app(app)

    # Register route blueprints
    register_routes(app)

    return app


app = create_app()


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=app.config.get("DEBUG", False),
    )
