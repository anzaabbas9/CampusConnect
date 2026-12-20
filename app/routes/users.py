"""
app/routes/users.py

Purpose: JSON API for the logged-in user's own account and role.

    GET /api/me  -> { "user": { "full_name", "email", "role" } }

The login page asks this after a Firebase login, to open the right pages for
the role: students go to /student/, staff to /staff/, admins to /admin/.

The role is read from the users table. It is never taken from the browser or
from the token, and it cannot be changed here. This answer only decides which
page to OPEN: the Student API and the Staff API check the role again on every
request.
"""

from flask import Blueprint, current_app, jsonify
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import User
from app.routes.student import get_verified_firebase_uid

users_api_bp = Blueprint("users_api", __name__, url_prefix="/api")


@users_api_bp.after_request
def do_not_store(response):
    """Personal data: browsers must not keep a copy."""
    response.headers["Cache-Control"] = "no-store"
    return response


@users_api_bp.get("/me")
def api_current_user():
    """Who is logged in, with the role stored in the database.

    401 - not logged in. 403 - logged in, but no CampusConnect account.
    """
    firebase_uid = get_verified_firebase_uid()
    if not firebase_uid:
        response = jsonify(error="Please log in to continue.")
        response.headers["WWW-Authenticate"] = "Bearer"
        return response, 401

    user = db.session.scalar(select(User).where(User.firebase_uid == firebase_uid))
    if user is None:
        return jsonify(error="Your account is not registered in CampusConnect."), 403
    return jsonify(
        user={"full_name": user.full_name, "email": user.email, "role": user.role}
    )


@users_api_bp.errorhandler(SQLAlchemyError)
def handle_database_error(error):
    """Log the details on the server; send only a general message."""
    db.session.rollback()
    current_app.logger.exception("User API database error: %s", error)
    return jsonify(error="Sorry, something went wrong. Please try again later."), 500
