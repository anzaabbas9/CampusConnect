"""
app/routes/admin_users.py

Purpose: User management for the Admin Module.

       /admin/users                              -> page: all users, with filters
       /admin/users/new                          -> page: create a user
       /admin/users/<id>                         -> page: one user, edit form
       GET  /api/admin/users                     -> the list of users
       POST /api/admin/users                     -> create a student or staff user
       GET  /api/admin/users/<id>                -> one user
       PATCH /api/admin/users/<id>               -> change name, role, department
       PUT  /api/admin/users/<id>/account        -> activate or deactivate
       POST /api/admin/users/<id>/password-email -> send the password e-mail again

Admin accounts can only be viewed: nobody can become an Admin here, and no
Admin can be changed. Nobody can be deleted, and an e-mail address or a
Firebase UID never changes. How an account is created, activated and
deactivated, and why no password is involved, is explained in
app/user_accounts.py.

These routes belong to the two Admin blueprints of app/routes/admin.py. So
require_logged_in_admin() also runs before every request here: 401 without a
login, 403 for everybody who is not an Admin.
"""

import re

from flask import current_app, g, jsonify, request
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload

from app.assign import count_open_assignments, department_locked
from app.extensions import db
from app.firebase_auth import inactive_firebase_uids
from app.models import Assignment, Complaint, ComplaintUpdate, Department, User
from app.routes.admin import (
    NAME_MAX,
    admin_api_bp,
    admin_bp,
    check_name,
    render_admin_page,
)
from app.routes.student import MAX_DB_INTEGER, _to_id, api_datetime
from app.user_accounts import (
    EMAIL_NOT_VALID,
    AccountError,
    PasswordEmailTooSoon,
    create_account,
    send_password_email,
    set_account_active,
)

# The same three roles as the database rule ck_users_role.
ROLES = ("Student", "Staff", "Admin")
# The roles that an admin can give to a user.
NEW_USER_ROLES = ("Student", "Staff")

EMAIL_MAX = 255  # same limit as the database column users.email
# Basic format only; whether the mailbox exists is seen when the e-mail is sent.
EMAIL_PATTERN = re.compile(r"[a-z0-9._%+'-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")


@admin_bp.get("/users")
def user_list():
    """All users, with search and filters."""
    return render_admin_page("admin_users.html", active_page="users", roles=ROLES)


@admin_bp.get("/users/new")
def user_new():
    """Form for a new student or staff user."""
    return render_admin_page(
        "admin_user_new.html",
        active_page="users",
        roles=NEW_USER_ROLES,
        name_max=NAME_MAX,
        email_max=EMAIL_MAX,
    )


@admin_bp.get("/users/<int:user_id>")
def user_detail(user_id):
    """One user: details and, except for admins, the edit form."""
    return render_admin_page(
        "admin_user_detail.html",
        active_page="users",
        user_id=user_id,
        name_max=NAME_MAX,
    )


def _user_json(user, inactive):
    """inactive: the result of inactive_firebase_uids(), None = not known.

    The Firebase UID is not sent: the page does not need it.
    """
    if inactive is None:
        account = "Unknown"
    else:
        account = "Inactive" if user.firebase_uid in inactive else "Active"
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "department": user.department.name if user.department else None,
        "account": account,
        "created_at": api_datetime(user.created_at),
    }


@admin_api_bp.get("/users")
def api_list_users():
    """All users, sorted by name.

    Optional, and combined with AND: ?q=<name or e-mail>  role=<role>
    department=<id> (only staff have a department).
    "total" is the number of users before filtering.
    """
    # PostgreSQL text cannot contain the invisible NUL character.
    args = {k: v.replace("\x00", "").strip() for k, v in request.args.items()}
    rules = []

    if args.get("q"):
        # autoescape: % and _ are searched as ordinary characters.
        rules.append(or_(
            User.full_name.icontains(args["q"], autoescape=True),
            User.email.icontains(args["q"], autoescape=True),
        ))
    if args.get("role"):
        if args["role"] not in ROLES:
            return jsonify(error="The role filter is not valid."), 400
        rules.append(User.role == args["role"])
    if args.get("department"):
        department_id = _to_id(args["department"])
        if department_id is None:
            return jsonify(error="The department filter is not valid."), 400
        rules.append(User.department_id == department_id)

    users = db.session.scalars(
        select(User)
        .where(*rules)
        .options(selectinload(User.department))
        .order_by(User.full_name, User.id)
    ).all()
    inactive = inactive_firebase_uids(user.firebase_uid for user in users)
    return jsonify(
        users=[_user_json(user, inactive) for user in users],
        total=db.session.scalar(select(func.count()).select_from(User)),
    )


# ---------------------------------------------------------------------------
# One user
# ---------------------------------------------------------------------------
def _role_locked(user_id):
    """Why this user's role cannot change, or None if it can.

    The complaint history must stay correct: a complaint belongs to a student,
    and an assignment to a staff member. So a role can only change while the
    user does not appear in the history at all.
    """
    reasons = []
    for word, model, rule in (
        ("submitted complaint", Complaint, Complaint.student_id == user_id),
        ("assignment", Assignment, or_(
            Assignment.staff_id == user_id, Assignment.assigned_by_id == user_id)),
        ("complaint update", ComplaintUpdate, ComplaintUpdate.author_id == user_id),
    ):
        count = db.session.scalar(select(func.count()).select_from(model).where(rule))
        if count:
            reasons.append(f"{count} {word}{'' if count == 1 else 's'}")
    if not reasons:
        return None
    return (
        "The role cannot be changed, because this user is part of the complaint "
        f"history: {', '.join(reasons)}."
    )


def _user_detail_json(user, inactive):
    """Everything the details page shows. For inactive see _user_json()."""
    data = _user_json(user, inactive)
    data["department_id"] = user.department_id
    data["editable"] = user.role in NEW_USER_ROLES
    if data["editable"]:
        departments = db.session.scalars(select(Department).order_by(Department.name))
        data["departments"] = [{"id": d.id, "name": d.name} for d in departments]
        data["role_locked"] = _role_locked(user.id)
        data["open_assignments"] = count_open_assignments(user.id)
    return data


@admin_api_bp.get("/users/<int:user_id>")
def api_get_user(user_id):
    """One user. Admins can be viewed, but "editable" is false for them."""
    user = db.session.get(User, user_id) if user_id <= MAX_DB_INTEGER else None
    if user is None:
        return jsonify(error="User not found."), 404
    return jsonify(
        user=_user_detail_json(user, inactive_firebase_uids([user.firebase_uid]))
    )


def _lock_user(user_id):
    """Find the user to change and lock the row until the transaction ends.

    Returns (user, None), or (None, the answer for the browser). The lock stops
    new complaints and assignments of this user in the meantime.
    """
    user = None
    if user_id <= MAX_DB_INTEGER:
        user = db.session.scalar(
            select(User).where(User.id == user_id).with_for_update()
        )
    if user is None:
        return None, (jsonify(error="User not found."), 404)
    if user.role not in NEW_USER_ROLES:
        db.session.rollback()  # release the lock
        return None, (jsonify(error="Admin accounts cannot be changed here."), 403)
    return user, None


def _check_changes(user, body):
    """Check the edit form against the user as it is now.

    Returns ((name, role, department_id), errors by field, status code).
    """
    errors, status = {}, 400
    name, name_error = check_name(body.get("full_name"))
    if name_error:
        errors["full_name"] = name_error

    role = body.get("role", user.role)  # not sent = keep the role
    department_id = None
    if role not in NEW_USER_ROLES:
        errors["role"] = "Please choose Student or Staff."
    elif role == "Staff":
        department_id = _to_id(body.get("department_id"))
        if department_id is None or db.session.get(Department, department_id) is None:
            errors["department_id"] = "Please choose a department."
    elif body.get("department_id") not in (None, ""):
        errors["department_id"] = "Only staff can have a department."

    if not errors:  # the values are valid, but are they possible now?
        reason = field = None
        if role != user.role:
            field, reason = "role", _role_locked(user.id)
        elif department_id != user.department_id:
            field, reason = "department_id", department_locked(user.id)
        if reason:
            errors[field], status = reason, 409
    return (name, role, department_id), errors, status


@admin_api_bp.patch("/users/<int:user_id>")
def api_update_user(user_id):
    """Change a student's or staff member's name, role or department.

    Body: { "full_name": "...", "role": "Student" or "Staff", "department_id": 1 }.
    Send the role only to change it, and the department only for staff.
    Everything else (e-mail, UID, password, ...) is ignored. Everything is
    saved in one transaction. Firebase is not involved: it knows no roles.
    """
    admin_id = g.current_admin.id
    user, refusal = _lock_user(user_id)
    if refusal:
        return refusal

    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    (name, role, department_id), errors, status = _check_changes(user, body)
    if errors:
        db.session.rollback()  # release the lock
        return jsonify(error="Nothing was changed.", errors=errors), status

    old_role = user.role
    user.full_name = name
    user.role = role
    user.department_id = department_id
    db.session.commit()  # errors are handled by handle_database_error() in admin.py
    current_app.logger.info(
        "Admin %s changed user %s (role %s -> %s).", admin_id, user_id, old_role, role
    )
    return api_get_user(user_id)


@admin_api_bp.put("/users/<int:user_id>/account")
def api_set_account(user_id):
    """Activate or deactivate a student's or staff member's login.

    Body: { "active": true } or { "active": false, "open_assignments": 2 }.
    For staff, open_assignments is the number of complaints in the warning that
    the admin has confirmed. If it is not right (any more), the answer is 409
    with the right number.

    The database is only READ here, and all of that happens before Firebase is
    changed. So no database error can leave this half done.
    """
    admin_id = g.current_admin.id
    body = request.get_json(silent=True)
    active = body.get("active") if isinstance(body, dict) else None
    if not isinstance(active, bool):
        return jsonify(error="Please choose to activate or deactivate the account."), 400

    # The lock also makes two requests for the same user wait for each other.
    user, refusal = _lock_user(user_id)
    if refusal:
        return refusal
    data = _user_detail_json(user, inactive=None)
    count = data["open_assignments"]
    if not active and user.role == "Staff" and body.get("open_assignments") != count:
        db.session.rollback()  # release the lock
        return jsonify(
            error="The number of complaints assigned to this person has changed. "
            "Please read the warning and try again.", open_assignments=count
        ), 409

    try:
        changed = set_account_active(user, active)
    except AccountError as error:
        return jsonify(error=str(error)), error.status
    finally:
        _release_lock()
    current_app.logger.info(
        "Admin %s %s user %s%s.", admin_id, "activated" if active else "deactivated",
        user_id, "" if changed else " (nothing to change)"
    )
    data["account"] = "Active" if active else "Inactive"
    return jsonify(user=data, changed=changed)


def _release_lock():
    """End a transaction that has written nothing. If this fails, the answer
    must still say what happened in Firebase, so the error is only logged."""
    try:
        db.session.rollback()
    except SQLAlchemyError as error:
        current_app.logger.warning("A lock was not released (%s).", type(error).__name__)


# ---------------------------------------------------------------------------
# Creating a user
# ---------------------------------------------------------------------------
def _validate_new_user(body):
    """Check the form. Returns (values for create_account(), errors by field)."""
    errors = {}
    name, name_error = check_name(body.get("full_name"))
    if name_error:
        errors["full_name"] = name_error

    email = body.get("email")
    email = email.strip().lower() if isinstance(email, str) else ""
    if len(email) > EMAIL_MAX or not EMAIL_PATTERN.fullmatch(email):
        errors["email"] = EMAIL_NOT_VALID

    role = body.get("role")
    department_id = None
    if role not in NEW_USER_ROLES:
        errors["role"] = "Please choose Student or Staff."
    elif role == "Staff":
        department_id = _to_id(body.get("department_id"))
        if department_id is None or db.session.get(Department, department_id) is None:
            errors["department_id"] = "Please choose a department."
    elif body.get("department_id") not in (None, ""):
        errors["department_id"] = "Only staff can have a department."
    return (name, email, role, department_id), errors


@admin_api_bp.post("/users")
def api_create_user():
    """Create a student or staff user, and send the e-mail for the password.

    Body: { "full_name": "...", "email": "...", "role": "Student" or "Staff",
    "department_id": 1 (only for staff) }. Everything else is ignored.
    201 with email_sent=false: the account exists, only the e-mail failed.
    """
    body = request.get_json(silent=True)
    values, errors = _validate_new_user(body if isinstance(body, dict) else {})
    if errors:
        return jsonify(error="Please correct the form.", errors=errors), 400

    admin_id = g.current_admin.id
    try:
        user = create_account(*values)
    except AccountError as error:
        errors = {error.field: str(error)} if error.field else {}
        return jsonify(error=str(error), errors=errors), error.status
    current_app.logger.info(
        "Admin %s created user %s (%s).", admin_id, user.id, user.role
    )
    return jsonify(
        user=_user_json(user, inactive=set()),  # a new account is active
        email_sent=send_password_email(user),
    ), 201


@admin_api_bp.post("/users/<int:user_id>/password-email")
def api_send_password_email(user_id):
    """Send the password e-mail again, to the address in the database.

    Not possible for admins: their accounts are managed in Firebase only.
    429 if an e-mail for this user was requested less than a minute ago.
    """
    user = db.session.get(User, user_id) if user_id <= MAX_DB_INTEGER else None
    if user is None or user.role not in NEW_USER_ROLES:
        return jsonify(error="Student or staff member not found."), 404
    try:
        sent = send_password_email(user)
    except PasswordEmailTooSoon as error:
        response = jsonify(error=str(error), retry_after=error.seconds)
        response.headers["Retry-After"] = str(error.seconds)
        return response, 429
    if not sent:
        return jsonify(error="The e-mail could not be sent. Please try again later."), 503
    return jsonify(email_sent=True)
