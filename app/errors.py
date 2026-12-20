"""
app/errors.py

Purpose: Friendly answers when something goes wrong.

    Pages (/login, /student/..., ...)  -> the page templates/error.html
    API   (/api/...)                   -> JSON: { "error": "message" }

Technical details are never sent to the browser. Flask writes them to the
server log. (With FLASK_DEBUG=1, Flask shows its own detailed page instead of
the 500 page below. That is only for developing.)
"""

from flask import json, render_template, request
from werkzeug.exceptions import HTTPException

from app.firebase_auth import FirebaseUnavailable

# HTTP status code -> (title, message). Other codes use DEFAULT_TEXT.
ERROR_TEXTS = {
    404: ("Page not found",
          "This page does not exist. The address may be wrong, or the page was moved."),
    405: ("This is not possible",
          "This address cannot be used in this way."),
    500: ("Something went wrong",
          "Sorry, something went wrong on the server. Please try again later."),
    503: ("Service not available",
          "The login service cannot be reached right now, so your login could not be checked. "
          "Please try again in a few minutes."),
}
DEFAULT_TEXT = ("Something went wrong", "Sorry, this request could not be completed.")

# The API has no "pages", so its 404 has its own wording.
API_NOT_FOUND = "This address does not exist."


def _is_api_request():
    return request.path == "/api" or request.path.startswith("/api/")


def _error_body(status_code):
    """The text for the browser, and its content type."""
    title, message = ERROR_TEXTS.get(status_code, DEFAULT_TEXT)
    if _is_api_request():
        if status_code == 404:
            message = API_NOT_FOUND
        return json.dumps({"error": message}), "application/json"
    page = render_template("error.html", code=status_code, title=title, message=message)
    return page, "text/html; charset=utf-8"


def handle_http_error(error):
    """404, 405, ... and 500 (Flask turns an unexpected error into a 500)."""
    response = error.get_response()  # keeps headers such as "Allow" of a 405
    if error.code is None or error.code < 400:
        return response
    response.data, response.content_type = _error_body(error.code)
    return response


def handle_firebase_unavailable(error):
    """Firebase could not be asked, so nobody can be let in (see
    verify_bearer_token() in app/firebase_auth.py)."""
    body, content_type = _error_body(503)
    return body, 503, {"Content-Type": content_type}


def init_error_pages(app):
    app.register_error_handler(HTTPException, handle_http_error)
    app.register_error_handler(FirebaseUnavailable, handle_firebase_unavailable)
