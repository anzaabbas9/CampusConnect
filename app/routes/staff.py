"""
app/routes/staff.py

Purpose: Everything for the Staff Module (Member 3):

1. HTML pages  (blueprint "staff", URL prefix /staff)
       /staff/                        -> Staff dashboard
       /staff/complaints              -> Complaints assigned to me
       /staff/complaints/<id>         -> Complaint details, history, update form

2. JSON API    (blueprint "staff_api", URL prefix /api/staff)
       GET  /api/staff/me                            -> who is logged in
       GET  /api/staff/complaints                    -> complaints assigned to me
       GET  /api/staff/complaints/<id>               -> one of them
       POST /api/staff/complaints/<id>/updates       -> add a note, change the
                                                        status, or both

AUTHENTICATION AND ACCESS
-------------------------
Login works exactly as in the Student Module: the user is found ONLY from a
verified Firebase ID token, and the ROLE comes from the users table.

A staff member can see and update a complaint only while it is assigned to
them (the assignments row with unassigned_at = NULL). Every other complaint is
answered with 404, exactly like a complaint that does not exist. After a
reassignment the previous staff member loses access.

The HTML pages contain no personal data: they are empty shells that
staff-common.js fills from the API after it has checked the login. There is no
sample data in this module.

Complaints are assigned with app/assign.py. See docs/staff-module.md.
"""

from flask import Blueprint, current_app, g, jsonify, render_template, request
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.firebase_auth import firebase_web_config
from app.models import Assignment, Category, Complaint, ComplaintUpdate, Status, User
from app.routes.student import (
    MAX_DB_INTEGER,
    api_datetime,
    get_verified_firebase_uid,
    serialize_update,
)

# The status changes staff may make. Closed is final: a closed complaint
# cannot be changed any more.
NEXT_STATUSES = {
    "Open": ["In Progress"],
    "In Progress": ["Resolved"],
    "Resolved": ["Closed", "In Progress"],
    "Closed": [],
}

# Changing to this status needs a note, so the student learns what was done.
NOTE_REQUIRED_STATUS = "Resolved"

NOTE_MAX = 1000  # the size of complaint_updates.note


# ===========================================================================
# 1. HTML pages
# ===========================================================================

# All page URLs in this blueprint start with /staff.
staff_bp = Blueprint("staff", __name__, url_prefix="/staff")


def render_staff_page(template_name, **context):
    """Render a staff page with the PUBLIC Firebase web config it needs to
    check the login in the browser."""
    return render_template(
        template_name, firebase_web_config=firebase_web_config(current_app), **context
    )


def _do_not_store(response):
    """Browsers must not keep a copy: computers may be shared."""
    response.headers["Cache-Control"] = "no-store"
    return response


staff_bp.after_request(_do_not_store)


@staff_bp.get("/")
def dashboard():
    """Staff dashboard: counts, complaints to work on, latest updates."""
    return render_staff_page("staff_dashboard.html", active_page="dashboard")


@staff_bp.get("/complaints")
def assigned_complaints():
    """List of the complaints assigned to the logged-in staff member."""
    return render_staff_page("staff_complaints.html", active_page="complaints")


@staff_bp.get("/complaints/<int:complaint_id>")
def complaint_detail(complaint_id):
    """One assigned complaint: details, history and the update form."""
    return render_staff_page(
        "staff_complaint_detail.html",
        active_page="complaints",
        complaint_id=complaint_id,
        note_max=NOTE_MAX,
    )


# ===========================================================================
# 2. JSON API
# ===========================================================================

# All API URLs in this blueprint start with /api/staff.
staff_api_bp = Blueprint("staff_api", __name__, url_prefix="/api/staff")
staff_api_bp.after_request(_do_not_store)


@staff_api_bp.before_request
def require_logged_in_staff():
    """Runs before EVERY Staff API request.

    401 - not logged in (no valid Firebase login).
    403 - logged in, but no CampusConnect account, or not Staff.
    Otherwise the staff member's User row is stored in g.current_staff.
    """
    firebase_uid = get_verified_firebase_uid()
    if not firebase_uid:
        response = jsonify(error="Please log in to continue.")
        response.headers["WWW-Authenticate"] = "Bearer"
        return response, 401

    user = db.session.scalar(select(User).where(User.firebase_uid == firebase_uid))
    if user is None:
        return jsonify(error="Your account is not registered in CampusConnect."), 403
    if user.role != "Staff":
        return jsonify(error="Only staff can use this page."), 403

    g.current_staff = user
    return None  # continue to the endpoint


# ---------------------------------------------------------------------------
# 2A. Finding and showing assigned complaints
# ---------------------------------------------------------------------------
def _assigned_to_me():
    """Rule used by every query: the complaint's CURRENT assignment is mine."""
    return (
        select(Assignment.id)
        .where(
            Assignment.complaint_id == Complaint.id,
            Assignment.staff_id == g.current_staff.id,
            Assignment.unassigned_at.is_(None),
        )
        .exists()
    )


def _my_complaints_query():
    """SELECT the complaints assigned to me, with everything the JSON needs."""
    return (
        select(Complaint)
        .where(_assigned_to_me())
        .options(
            selectinload(Complaint.category).selectinload(Category.department),
            selectinload(Complaint.status),
            selectinload(Complaint.student),
            selectinload(Complaint.assignments),
            selectinload(Complaint.updates).selectinload(ComplaintUpdate.author),
            selectinload(Complaint.updates).selectinload(ComplaintUpdate.old_status),
            selectinload(Complaint.updates).selectinload(ComplaintUpdate.new_status),
        )
    )


def _find_my_complaint(complaint_id):
    """One complaint assigned to me, or None."""
    if complaint_id > MAX_DB_INTEGER:
        return None
    return db.session.scalar(_my_complaints_query().where(Complaint.id == complaint_id))


def _not_found():
    return jsonify(error="Complaint not found."), 404


def serialize_complaint(complaint):
    """The Complaint object the staff pages read.

    Of the student, only the name is sent: no e-mail and no Firebase uid.
    """
    current = next(a for a in complaint.assignments if a.unassigned_at is None)
    return {
        "id": complaint.id,
        "title": complaint.title,
        "description": complaint.description,
        "category_id": complaint.category_id,
        "category": complaint.category.name,
        "department": complaint.category.department.name,
        "status": complaint.status.name,
        "next_statuses": NEXT_STATUSES[complaint.status.name],
        "student_name": complaint.student.full_name,
        "assigned_at": api_datetime(current.assigned_at),
        "created_at": api_datetime(complaint.created_at),
        "updated_at": api_datetime(complaint.updated_at),
        "updates": [serialize_update(u) for u in complaint.updates],
    }


@staff_api_bp.get("/me")
def api_current_staff():
    """The logged-in staff member's own name, e-mail and department."""
    staff = g.current_staff
    return jsonify(
        staff={
            "full_name": staff.full_name,
            "email": staff.email,
            "department": staff.department.name,
        }
    )


@staff_api_bp.get("/complaints")
def api_list_complaints():
    """All complaints currently assigned to me (newest first), with updates.

    Search, filters and sorting happen in the browser.
    """
    query = _my_complaints_query().order_by(
        Complaint.created_at.desc(), Complaint.id.desc()
    )
    return jsonify(
        complaints=[serialize_complaint(c) for c in db.session.scalars(query)]
    )


@staff_api_bp.get("/complaints/<int:complaint_id>")
def api_get_complaint(complaint_id):
    """One complaint assigned to me. 404 for every other complaint."""
    complaint = _find_my_complaint(complaint_id)
    if complaint is None:
        return _not_found()
    return jsonify(complaint=serialize_complaint(complaint))


# ---------------------------------------------------------------------------
# 2B. Adding an update
# ---------------------------------------------------------------------------
def _clean_note(value):
    """Trim the ends, keep line breaks. PostgreSQL text cannot contain the
    invisible NUL character. A blank note becomes "" (saved as NULL)."""
    if not isinstance(value, str):
        return ""
    return value.replace("\x00", "").replace("\r\n", "\n").strip()


def validate_update(body, status_name):
    """Check the POST body against the complaint's status_name.

    Returns (note, new_status, errors). new_status is None for a note only.
    errors uses the form's field names as keys.
    """
    note = _clean_note(body.get("note"))
    new_status = body.get("new_status") or None
    errors = {}

    if new_status is not None and new_status not in NEXT_STATUSES[status_name]:
        errors["new_status"] = "This status change is not allowed."
    if len(note) > NOTE_MAX:
        errors["note"] = f"The note must be {NOTE_MAX} characters or fewer."
    elif not note and new_status is None:
        errors["note"] = "Please write a note or choose a new status."
    elif not note and new_status == NOTE_REQUIRED_STATUS:
        errors["note"] = "Please write a note that tells the student what was done."
    return note, new_status, errors


@staff_api_bp.post("/complaints/<int:complaint_id>/updates")
def api_add_update(complaint_id):
    """Add a note, change the status, or both.

    Body: { "note", "new_status", "current_status" }. current_status is the
    status the page was showing. If the complaint has a different status by
    now, nothing is saved and the answer is 409, so that nobody changes a
    complaint based on an old page.

    The update, the new status and updated_at are saved in ONE transaction.
    """
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="The request body must be a JSON object."), 400

    # Lock the complaint first, THEN check the assignment: a reassignment
    # (app/assign.py) takes the same lock, so it cannot happen in between.
    if complaint_id <= MAX_DB_INTEGER:
        db.session.execute(
            select(Complaint.id).where(Complaint.id == complaint_id).with_for_update()
        )
    complaint = _find_my_complaint(complaint_id)
    if complaint is None:
        db.session.rollback()  # release the lock
        return _not_found()

    old_status = complaint.status
    if body.get("current_status") != old_status.name:
        db.session.rollback()
        return jsonify(
            error="This complaint has changed since you opened it. "
            "Please reload the page and try again."
        ), 409
    if not NEXT_STATUSES[old_status.name]:
        db.session.rollback()
        return jsonify(error="This complaint is closed and cannot be changed."), 409

    note, new_status_name, errors = validate_update(body, old_status.name)
    if errors:
        db.session.rollback()
        return jsonify(errors=errors), 400

    update = ComplaintUpdate(note=note or None)
    if new_status_name is not None:
        new_status = db.session.scalars(
            select(Status).where(Status.name == new_status_name)
        ).one()
        update.old_status = old_status
        update.new_status = new_status
        complaint.status = new_status
    update.author = g.current_staff
    complaint.updates.append(update)
    complaint.updated_at = func.now()

    # Errors are handled by handle_database_error below.
    db.session.flush()
    result = serialize_complaint(complaint)
    db.session.commit()
    return jsonify(complaint=result), 201


@staff_api_bp.errorhandler(SQLAlchemyError)
def handle_database_error(error):
    """Any database error in the Staff API: undo the transaction, log the
    details on the server, and send only a general message to the browser."""
    db.session.rollback()
    current_app.logger.exception("Staff API database error: %s", error)
    return jsonify(error="Sorry, something went wrong. Please try again later."), 500
