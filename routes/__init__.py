"""Routes package for PET HUB.

Stage 1 registers a clean foundation Blueprint containing only the home route.
Additional module blueprints (clinic, grooming, boarding, shop, auth, customer,
and admin) will be registered here in upcoming stages.
"""

from flask import Blueprint, render_template

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def home():
    """Render the Stage 1 foundation homepage."""
    return render_template("index.html")


def register_routes(app):
    """Attach all active blueprints to the Flask application."""
    app.register_blueprint(main_bp)
