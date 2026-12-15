"""SQLite database connection and initialization helpers for PET HUB.

Stage 1 sets up reusable database connections with foreign key enforcement
and ensures the database file is created cleanly. Business tables will be
added in Stage 2.
"""

import os
import sqlite3
from flask import current_app, g


def get_db_connection(db_path=None):
    """Create and return a new SQLite connection with foreign keys enabled.

    Args:
        db_path: Optional path to the SQLite file. Uses Flask config if omitted.

    Returns:
        sqlite3.Connection configured with Row factory and foreign keys ON.
    """
    if db_path is None:
        db_path = current_app.config["DATABASE_PATH"]

    # Ensure the parent directory (database/) exists before connecting
    os.makedirs(os.path.dirname(db_path), exist_ok=True)

    conn = sqlite3.connect(db_path)
    # Return rows as dictionary-like objects (row["column_name"])
    conn.row_factory = sqlite3.Row
    # SQLite disables foreign keys per connection by default; enable them here
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def get_db():
    """Get a request-scoped SQLite connection stored on Flask's `g` object."""
    if "db" not in g:
        g.db = get_db_connection()
    return g.db


def close_db(exception=None):
    """Close the request-scoped SQLite connection at the end of a request."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(db_path):
    """Initialize the SQLite database file and verify connectivity.

    Note: Stage 1 only prepares the database file and checks foreign keys.
    All 14 application tables will be created here in Stage 2.
    """
    conn = get_db_connection(db_path)
    try:
        # Verify the database responds and foreign keys are active
        fk_status = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        if fk_status != 1:
            raise RuntimeError("Failed to enable SQLite foreign key support.")
        conn.commit()
    finally:
        conn.close()


def init_app(app):
    """Register database teardown and initialize the database on app setup."""
    app.teardown_appcontext(close_db)
    init_db(app.config["DATABASE_PATH"])
