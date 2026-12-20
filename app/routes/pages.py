"""
app/routes/pages.py

Purpose: Serves the HTML pages (login, dashboard, complaint detail).

For now it has the login page (the home page leads there) and a health check.
The other pages will be added in a later step.
"""

from flask import Blueprint, current_app, jsonify, redirect, render_template, url_for
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.firebase_auth import firebase_web_config

# A blueprint is a named group of routes. create_app() registers it on the app.
pages_bp = Blueprint("pages", __name__)


@pages_bp.get("/")
def home():
    """Home page: there is nothing to show before login, so go to /login.

    The login page sends students who are already logged in to /student/.
    """
    return redirect(url_for("pages.login"))


@pages_bp.get("/login")
def login():
    """Login page (Firebase email + password, handled in the browser).

    Only the PUBLIC Firebase web config is put in the page. The page never
    asks for a role: the role is stored in the users table.
    """
    return render_template(
        "login.html", firebase_web_config=firebase_web_config(current_app)
    )


@pages_bp.get("/health")
def health():
    """Health check: reports whether the app and the database are working.

    Returns JSON with HTTP 200 when everything is fine,
    or HTTP 503 ("Service Unavailable") when the database cannot be reached.
    """
    try:
        # The simplest possible query. It reads no tables, so it works
        # before any tables exist.
        db.session.execute(text("SELECT 1"))
        database = "connected"
    except SQLAlchemyError as error:
        # Write the details to the server log only, never to the web page.
        current_app.logger.warning("Health check: database unreachable: %s", error)
        # Clean up the failed session so it does not affect later requests.
        db.session.rollback()
        database = "unreachable"

    if database == "connected":
        return jsonify(status="ok", database=database), 200
    return jsonify(status="error", database=database), 503
