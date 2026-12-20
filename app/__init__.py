"""
app/__init__.py

Purpose: Creates the Flask app (the 'application factory') and connects the
database, migrations and routes.

An "application factory" is a function that builds and returns a new app.
Using one (instead of a global app object) makes it easy to create apps with
different settings later, for example a separate app for automated tests.
"""

import logging

from flask import Flask

from app.errors import init_error_pages
from app.extensions import db, migrate
from app.firebase_auth import init_firebase
# These three add their routes to the Admin blueprints.
from app.routes import admin_departments, admin_reports, admin_users  # noqa: F401
from app.routes.admin import admin_api_bp, admin_bp
from app.routes.pages import pages_bp
from app.routes.staff import staff_api_bp, staff_bp
from app.routes.student import student_api_bp, student_bp
from app.routes.users import users_api_bp
from app.security_headers import init_security_headers
from config import Config

# Settings the app cannot run without, and the .env variable each one comes from.
REQUIRED_SETTINGS = {
    "SECRET_KEY": "SECRET_KEY",
    "SQLALCHEMY_DATABASE_URI": "DATABASE_URL",
}


def create_app(config_class=Config):
    """Build and return a configured Flask app."""

    # 1. Create the app. __name__ tells Flask where to find the
    #    templates/ and static/ folders (inside the app/ package).
    app = Flask(__name__)

    # 2. Load the settings from config.py.
    app.config.from_object(config_class)

    #    Without debug mode, Flask writes only warnings and errors to the
    #    server log. Our "info" messages are needed too: they record who
    #    changed, activated or deactivated an account.
    if not app.debug:
        app.logger.setLevel(logging.INFO)

    # 3. Stop early with a clear message if a required setting is missing,
    #    instead of failing later with a confusing error.
    missing = [env_name for key, env_name in REQUIRED_SETTINGS.items()
               if not app.config.get(key)]
    if missing:
        raise RuntimeError(
            "Missing required setting(s): " + ", ".join(missing) + ". "
            "Copy .env.example to .env and fill in real values."
        )

    # 4. Connect the shared extensions to this app.
    #    First load the models, so all 7 tables are registered with
    #    db.metadata before Flask-Migrate starts. Flask-Migrate compares
    #    db.metadata with the real database to write migrations, so any
    #    model not loaded here would be invisible to it.
    #    "from app import models" (not "import app.models") is used because
    #    "import app.models" would replace the local variable "app" above.
    from app import models  # noqa: F401  (imported only to register the models)

    db.init_app(app)
    migrate.init_app(app, db)

    #    Firebase Admin SDK (verifies logins). If it is not configured, the
    #    app still starts, but every API login is refused with 401.
    init_firebase(app)

    # 5. Register blueprints (groups of routes).
    app.register_blueprint(pages_bp)
    app.register_blueprint(student_bp)  # Student Module pages (/student/...)
    app.register_blueprint(student_api_bp)  # Student API (/api/student/...)
    app.register_blueprint(staff_bp)  # Staff Module pages (/staff/...)
    app.register_blueprint(staff_api_bp)  # Staff API (/api/staff/...)
    app.register_blueprint(admin_bp)  # Admin Module pages (/admin/...)
    app.register_blueprint(admin_api_bp)  # Admin API (/api/admin/...)
    app.register_blueprint(users_api_bp)  # Who is logged in (/api/me)

    #    Error pages, and security headers for every answer.
    init_error_pages(app)
    init_security_headers(app)

    # 6. Register command-line commands (run with "flask --app run.py ...").
    #    seed-statuses inserts the four complaint statuses if they are missing.
    #    seed-initial-data fills an empty database with departments and categories.
    #    assign-complaint assigns a complaint to a staff member.
    #    check-users compares the users table with Firebase (read-only).
    from app.assign import assign_complaint_command
    from app.seed import seed_initial_data_command, seed_statuses_command
    from app.user_accounts import check_users_command

    app.cli.add_command(seed_statuses_command)
    app.cli.add_command(seed_initial_data_command)
    app.cli.add_command(assign_complaint_command)
    app.cli.add_command(check_users_command)

    return app
