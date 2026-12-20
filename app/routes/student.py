"""
app/routes/student.py

Purpose: Everything for the Student Module (Member 2):

1. HTML pages  (blueprint "student", URL prefix /student)
       /student/                        -> Student dashboard
       /student/complaints              -> My Complaints (search + filters)
       /student/complaints/new          -> Submit a complaint
       /student/complaints/<id>         -> Complaint details + update history

2. JSON API    (blueprint "student_api", URL prefix /api/student)
       GET  /api/student/me                          -> who is logged in
       GET  /api/student/complaints                  -> my complaints
       GET  /api/student/complaints/<id>             -> one of my complaints
       GET  /api/student/complaint-options           -> lists for the form
       POST /api/student/complaints                  -> submit a complaint

PREVIEW MODE (sample data)
--------------------------
USE_SAMPLE_DATA = True makes the pages show clearly labelled SAMPLE
complaints from student-sample-data.js, and NOT call the API. False is the
real mode: every page needs a Firebase login and shows only PostgreSQL data.
Real mode never falls back to sample data; if something fails, the page shows
an error instead.

AUTHENTICATION
--------------
Every API request must come from a logged-in student. The student is found
ONLY from a verified Firebase ID token (app/firebase_auth.py), never from an
id or role sent by the browser. The ROLE comes from the users table.
get_verified_firebase_uid() is the single place where Firebase plugs in.
docs/student-module-integration.md (Part F) describes the whole flow.

The HTML pages contain no personal data: they are empty shells that
student-common.js fills from the API after it has checked the login. Visitors
who are not logged in are sent to /login. The API is the real protection.
"""

from datetime import timezone

from flask import Blueprint, current_app, g, jsonify, render_template, request
from sqlalchemy import case, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.firebase_auth import firebase_web_config, verify_bearer_token
from app.models import (
    Assignment,
    Category,
    Complaint,
    ComplaintUpdate,
    Department,
    Status,
    User,
)

# ===========================================================================
# 1. HTML pages
# ===========================================================================

# All page URLs in this blueprint start with /student.
student_bp = Blueprint("student", __name__, url_prefix="/student")

# True  -> pages show SAMPLE data (frontend preview only, nothing is saved).
# False -> pages call the real API below (needs Firebase login to work).
USE_SAMPLE_DATA = False


def render_student_page(template_name, **context):
    """Render a student page and tell it whether to use sample data.

    In real mode the page also gets the PUBLIC Firebase web config, so it can
    check the login in the browser.
    """
    return render_template(
        template_name,
        use_sample_data=USE_SAMPLE_DATA,
        firebase_web_config=None if USE_SAMPLE_DATA else firebase_web_config(current_app),
        **context,
    )


def _do_not_store(response):
    """Tell browsers not to keep a copy, so the next person at a shared
    computer cannot see a student's data after logout."""
    response.headers["Cache-Control"] = "no-store"
    return response


student_bp.after_request(_do_not_store)


@student_bp.get("/")
def dashboard():
    """Student dashboard: summary counts and the most recent complaints."""
    return render_student_page("student_dashboard.html", active_page="dashboard")


@student_bp.get("/complaints")
def my_complaints():
    """List of the logged-in student's complaints, with search and filters."""
    return render_student_page("student_complaints.html", active_page="complaints")


@student_bp.get("/complaints/new")
def submit_complaint():
    """Form for submitting a new complaint."""
    return render_student_page("student_submit_complaint.html", active_page="submit")


@student_bp.get("/complaints/<int:complaint_id>")
def complaint_detail(complaint_id):
    """One complaint: details, current status and its complaint updates.

    <int:complaint_id> means Flask only accepts whole numbers here, so a URL
    like /student/complaints/abc returns 404 automatically.
    """
    return render_student_page(
        "student_complaint_detail.html",
        active_page="complaints",
        complaint_id=complaint_id,
    )


# ===========================================================================
# 2. JSON API
# ===========================================================================

# All API URLs in this blueprint start with /api/student.
student_api_bp = Blueprint("student_api", __name__, url_prefix="/api/student")
student_api_bp.after_request(_do_not_store)

# Validation limits. They match student-validation.js and the CHECK rules /
# column sizes of the complaints table.
TITLE_MIN = 5
TITLE_MAX = 100
DESCRIPTION_MIN = 20
DESCRIPTION_MAX = 1000

# The largest id a PostgreSQL INTEGER column can hold. Anything bigger cannot
# exist, and asking PostgreSQL for it would be a database error.
MAX_DB_INTEGER = 2_147_483_647

# The note of the first update that every new complaint gets.
INITIAL_UPDATE_NOTE = "Complaint submitted."

# The status every new complaint starts with (looked up by name, never by id).
INITIAL_STATUS_NAME = "Open"


# ---------------------------------------------------------------------------
# 2A. Authentication
# ---------------------------------------------------------------------------
def get_verified_firebase_uid():
    """Return the verified Firebase uid of the logged-in user, or None.

    Reads "Authorization: Bearer <Firebase ID token>" and verifies it with the
    Firebase Admin SDK (app/firebase_auth.py). Returns None when the token is
    missing, invalid, expired or revoked, or Firebase is not configured; the
    API then answers 401. There is deliberately NO setting, header or query
    value that skips this check.
    """
    return verify_bearer_token(request.headers.get("Authorization"))


def _auth_error(status_code, message):
    response = jsonify(error=message)
    response.status_code = status_code
    if status_code == 401:
        # Tells API clients which kind of login is expected.
        response.headers["WWW-Authenticate"] = "Bearer"
    return response


@student_api_bp.before_request
def require_logged_in_student():
    """Runs before EVERY Student API request.

    401 - not logged in (no valid Firebase login).
    403 - logged in, but no CampusConnect account, or not a Student.
    Otherwise the student's User row is stored in g.current_student.
    """
    firebase_uid = get_verified_firebase_uid()
    if not firebase_uid:
        return _auth_error(401, "Please log in to continue.")

    user = db.session.scalar(select(User).where(User.firebase_uid == firebase_uid))
    if user is None:
        return _auth_error(403, "Your account is not registered in CampusConnect.")
    if user.role != "Student":
        return _auth_error(403, "Only students can use this page.")

    g.current_student = user
    return None  # continue to the endpoint


# ---------------------------------------------------------------------------
# 2B. Turning database rows into JSON
# ---------------------------------------------------------------------------
def api_datetime(value):
    """Format a date/time as UTC ISO 8601, e.g. "2026-11-26T08:15:00Z".

    Every API date uses exactly this format, so the frontend can sort dates
    as text. A value without a timezone is treated as UTC.
    """
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def serialize_update(update):
    return {
        "id": update.id,
        "created_at": api_datetime(update.created_at),
        "author_name": update.author.full_name,
        "author_role": update.author.role,
        "note": update.note,
        "old_status": update.old_status.name if update.old_status else None,
        "new_status": update.new_status.name if update.new_status else None,
    }


def serialize_complaint(complaint):
    """The Complaint object the student pages read (see the API contract).

    Only these fields are sent. Staff e-mails, Firebase uids and other
    students' data are never included.
    """
    current = next(
        (a for a in complaint.assignments if a.unassigned_at is None), None
    )
    return {
        "id": complaint.id,
        "title": complaint.title,
        "description": complaint.description,
        "category_id": complaint.category_id,
        "category": complaint.category.name,
        "department": complaint.category.department.name,
        "status": complaint.status.name,
        "assigned_to": current.staff.full_name if current else None,
        "created_at": api_datetime(complaint.created_at),
        "updated_at": api_datetime(complaint.updated_at),
        "updates": [serialize_update(u) for u in complaint.updates],
    }


def _my_complaints_query():
    """SELECT the logged-in student's complaints, with everything the JSON
    needs loaded in a few queries (instead of one query per complaint)."""
    return (
        select(Complaint)
        .where(Complaint.student_id == g.current_student.id)
        .options(
            selectinload(Complaint.category).selectinload(Category.department),
            selectinload(Complaint.status),
            selectinload(Complaint.assignments).selectinload(Assignment.staff),
            selectinload(Complaint.updates).selectinload(ComplaintUpdate.author),
            selectinload(Complaint.updates).selectinload(ComplaintUpdate.old_status),
            selectinload(Complaint.updates).selectinload(ComplaintUpdate.new_status),
        )
    )


# ---------------------------------------------------------------------------
# 2C. Validation of a new complaint (same rules as student-validation.js)
# ---------------------------------------------------------------------------
def _clean_line(value):
    """Trim the ends and squash runs of spaces into one (like cleanLine)."""
    return " ".join(_without_nul(value).split()) if isinstance(value, str) else ""


def _clean_text(value):
    """Trim the ends, keep line breaks (like cleanText)."""
    if not isinstance(value, str):
        return ""
    return _without_nul(value).replace("\r\n", "\n").strip()


def _without_nul(value):
    """PostgreSQL text cannot contain the invisible NUL character."""
    return value.replace("\x00", "")


def _to_id(value):
    """A whole number that can be a database id, or None.

    Accepts 5 and "5", not 5.5, True, "\u00b2" or numbers too big for an id.
    """
    if isinstance(value, str):
        value = value.strip()
        if not (value.isascii() and value.isdigit() and len(value) <= 10):
            return None
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 < value <= MAX_DB_INTEGER else None


def _has_letter(text):
    return any(ch.isalpha() for ch in text)


def validate_new_complaint(body):
    """Check the POST body. Returns (cleaned values, errors).

    errors uses the frontend's field names as keys, so the form can show each
    message next to its field. Any other keys in the body (for example a
    student id or a status) are ignored.
    """
    title = _clean_line(body.get("title"))
    description = _clean_text(body.get("description"))
    category_id = _to_id(body.get("category_id"))
    errors = {}

    if not title:
        errors["title"] = "Please enter a title for your complaint."
    elif len(title) < TITLE_MIN:
        errors["title"] = f"The title must be at least {TITLE_MIN} characters."
    elif len(title) > TITLE_MAX:
        errors["title"] = f"The title must be {TITLE_MAX} characters or fewer."
    elif not _has_letter(title):
        errors["title"] = "The title must contain words, not only numbers or symbols."

    category = None
    if body.get("category_id") in (None, ""):
        errors["category_id"] = "Please choose a category."
    elif category_id is None:
        errors["category_id"] = "Please choose a valid category from the list."
    else:
        category = db.session.get(Category, category_id)
        if category is None:
            errors["category_id"] = "Please choose a valid category from the list."

    if not description:
        errors["description"] = "Please describe the problem."
    elif len(description) < DESCRIPTION_MIN:
        errors["description"] = (
            f"Please give more detail (at least {DESCRIPTION_MIN} characters)."
        )
    elif len(description) > DESCRIPTION_MAX:
        errors["description"] = (
            f"The description must be {DESCRIPTION_MAX} characters or fewer."
        )
    elif not _has_letter(description):
        errors["description"] = (
            "The description must contain words, not only numbers or symbols."
        )

    cleaned = {"title": title, "description": description, "category": category}
    return cleaned, errors


# ---------------------------------------------------------------------------
# 2D. Endpoints
# ---------------------------------------------------------------------------
@student_api_bp.get("/me")
def api_current_student():
    """The logged-in student's own name and e-mail (for the page header and
    the dashboard welcome). The login page also uses it to check the account."""
    student = g.current_student
    return jsonify(student={"full_name": student.full_name, "email": student.email})


@student_api_bp.get("/complaints")
def api_list_complaints():
    """All complaints of the logged-in student (newest first), with updates.

    Search, filters and sorting happen in the browser.
    """
    query = _my_complaints_query().order_by(
        Complaint.created_at.desc(), Complaint.id.desc()
    )
    complaints = db.session.scalars(query).all()
    return jsonify(complaints=[serialize_complaint(c) for c in complaints])


@student_api_bp.get("/complaints/<int:complaint_id>")
def api_get_complaint(complaint_id):
    """One complaint of the logged-in student.

    404 if it does not exist OR belongs to another student, so students
    cannot find out which complaint numbers exist.
    """
    complaint = None
    if complaint_id <= MAX_DB_INTEGER:
        complaint = db.session.scalar(
            _my_complaints_query().where(Complaint.id == complaint_id)
        )
    if complaint is None:
        return jsonify(error="Complaint not found."), 404
    return jsonify(complaint=serialize_complaint(complaint))


@student_api_bp.get("/complaint-options")
def api_complaint_options():
    """Lists for the submit form and the My Complaints filters.

    Categories come with their department name, because some names (such as
    "Other") exist in several departments. Statuses are in workflow order.
    """
    rows = db.session.execute(
        select(Category, Department.name)
        .join(Department, Category.department_id == Department.id)
        .order_by(
            Department.name,
            case((Category.name == "Other", 1), else_=0),  # "Other" last
            Category.name,
        )
    )
    categories = [
        {
            "id": category.id,
            "name": category.name,
            "department_id": category.department_id,
            "department": department_name,
        }
        for category, department_name in rows
    ]
    statuses = db.session.scalars(
        select(Status.name).order_by(Status.sort_order)
    ).all()
    return jsonify(categories=categories, statuses=statuses)


@student_api_bp.post("/complaints")
def api_create_complaint():
    """Submit a new complaint for the logged-in student.

    In ONE transaction:
      1. the complaint (owner = logged-in student, status = Open), and
      2. its first update ("Complaint submitted.", new status Open).
    If anything fails, both are rolled back and nothing is saved.
    """
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="The request body must be a JSON object."), 400

    cleaned, errors = validate_new_complaint(body)
    if errors:
        return jsonify(errors=errors), 400

    # Read the role again and lock the row until the complaint is saved: an
    # admin can change a role only for a user without complaints.
    student = g.current_student
    db.session.refresh(student, with_for_update={"read": True})
    if student.role != "Student":
        db.session.rollback()  # release the lock
        return _auth_error(403, "Only students can use this page.")

    open_status = db.session.scalar(
        select(Status).where(Status.name == INITIAL_STATUS_NAME)
    )
    if open_status is None:
        current_app.logger.error(
            "Cannot create complaint: status %r is missing. "
            "Run 'flask --app run.py seed-statuses'.",
            INITIAL_STATUS_NAME,
        )
        return jsonify(error="Sorry, complaints cannot be submitted right now."), 500

    complaint = Complaint(
        title=cleaned["title"],
        description=cleaned["description"],
        category=cleaned["category"],
        student=student,
        status=open_status,
    )
    first_update = ComplaintUpdate(
        complaint=complaint,
        author=student,
        note=INITIAL_UPDATE_NOTE,
        old_status=None,
        new_status=open_status,
    )
    db.session.add_all([complaint, first_update])
    db.session.commit()  # errors are handled by handle_database_error below

    # Reload with everything serialize_complaint needs (and the dates that
    # PostgreSQL filled in).
    saved = db.session.scalar(
        _my_complaints_query().where(Complaint.id == complaint.id)
    )
    return jsonify(complaint=serialize_complaint(saved)), 201


@student_api_bp.errorhandler(SQLAlchemyError)
def handle_database_error(error):
    """Any database error in the Student API: undo the transaction, log the
    details on the server, and send only a general message to the browser."""
    db.session.rollback()
    current_app.logger.exception("Student API database error: %s", error)
    return jsonify(error="Sorry, something went wrong. Please try again later."), 500
