"""
app/routes/admin.py

Purpose: Everything for the Admin Module:

1. HTML pages  (blueprint "admin", URL prefix /admin)
       /admin/                        -> Admin dashboard
       /admin/complaints              -> All complaints: search and filters
       /admin/complaints/<id>         -> Complaint details, history, assignment
       /admin/staff                   -> All staff: search and filters
       /admin/staff/<id>              -> Staff details, workload, edit form

2. JSON API    (blueprint "admin_api", URL prefix /api/admin)
       GET  /api/admin/me                          -> who is logged in
       GET  /api/admin/dashboard                   -> numbers, newest complaints
       GET  /api/admin/complaint-options           -> lists for the filters
       GET  /api/admin/complaints                  -> all complaints, filtered
       GET  /api/admin/complaints/<id>             -> one complaint with history
       POST /api/admin/complaints/<id>/assignments -> assign or reassign it
       GET  /api/admin/staff                       -> all staff with workload
       GET  /api/admin/staff/<id>                  -> one staff member
       PATCH /api/admin/staff/<id>                 -> correct name or department

An admin can read every complaint and decide WHO works on it. There is no
endpoint for changing a complaint's status, adding a remark, or editing or
deleting complaints or history: that work is done by staff
(app/routes/staff.py). Nobody's role can be changed here.

AUTHENTICATION AND ACCESS
-------------------------
Login works exactly as in the Student and Staff Modules: the user is found
ONLY from a verified Firebase ID token, and the ROLE comes from the users
table. Nobody can become an Admin through the browser or through a token.

require_logged_in_admin() runs before EVERY Admin API request, so a new
endpoint in this file is protected automatically.

The HTML pages contain no data: they are empty shells that admin-common.js
fills from the API after it has checked the login.
"""

from flask import Blueprint, current_app, g, jsonify, render_template, request
from sqlalchemy import String, and_, case, cast, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import aliased, selectinload

from app.assign import AssignmentError, assign_complaint
from app.extensions import db
from app.firebase_auth import firebase_web_config, inactive_firebase_uids
from app.models import (
    Assignment,
    Category,
    Complaint,
    ComplaintUpdate,
    Department,
    Status,
    User,
)
from app.routes.student import (
    MAX_DB_INTEGER,
    _has_letter,
    _to_id,
    api_datetime,
    get_verified_firebase_uid,
    serialize_update,
)


def _do_not_store(response):
    """Browsers must not keep a copy: computers may be shared."""
    response.headers["Cache-Control"] = "no-store"
    return response


# ===========================================================================
# 1. HTML pages
# ===========================================================================

# All page URLs in this blueprint start with /admin.
admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
admin_bp.after_request(_do_not_store)


# A staff member's name: same limit as the database column.
NAME_MAX = 100


def render_admin_page(template_name, **context):
    """Render an admin page with the PUBLIC Firebase web config it needs to
    check the login in the browser."""
    return render_template(
        template_name, firebase_web_config=firebase_web_config(current_app), **context
    )


@admin_bp.get("/")
def dashboard():
    """Admin dashboard."""
    return render_admin_page("admin_dashboard.html", active_page="dashboard")


@admin_bp.get("/complaints")
def complaints():
    """All complaints of the university, with search and filters."""
    return render_admin_page("admin_complaints.html", active_page="complaints")


@admin_bp.get("/complaints/<int:complaint_id>")
def complaint_detail(complaint_id):
    """One complaint: details, history and the assignment form."""
    return render_admin_page(
        "admin_complaint_detail.html",
        active_page="complaints",
        complaint_id=complaint_id,
    )


@admin_bp.get("/staff")
def staff_list():
    """All staff members, with search and filters."""
    return render_admin_page("admin_staff.html", active_page="staff")


@admin_bp.get("/staff/<int:staff_id>")
def staff_detail(staff_id):
    """One staff member: details, complaints and the edit form."""
    return render_admin_page(
        "admin_staff_detail.html",
        active_page="staff",
        staff_id=staff_id,
        name_max=NAME_MAX,
    )


# ===========================================================================
# 2. JSON API
# ===========================================================================

# All API URLs in this blueprint start with /api/admin.
admin_api_bp = Blueprint("admin_api", __name__, url_prefix="/api/admin")
admin_api_bp.after_request(_do_not_store)


@admin_api_bp.before_request
def require_logged_in_admin():
    """Runs before EVERY Admin API request.

    401 - not logged in (no valid Firebase login).
    403 - logged in, but no CampusConnect account, or not an Admin.
    Otherwise the admin's User row is stored in g.current_admin.
    """
    firebase_uid = get_verified_firebase_uid()
    if not firebase_uid:
        response = jsonify(error="Please log in to continue.")
        response.headers["WWW-Authenticate"] = "Bearer"
        return response, 401

    user = db.session.scalar(select(User).where(User.firebase_uid == firebase_uid))
    if user is None:
        return jsonify(error="Your account is not registered in CampusConnect."), 403
    if user.role != "Admin":
        return jsonify(error="Only administrators can use this page."), 403

    g.current_admin = user
    return None  # continue to the endpoint


@admin_api_bp.get("/me")
def api_current_admin():
    """The logged-in admin's own name and e-mail."""
    admin = g.current_admin
    return jsonify(admin={"full_name": admin.full_name, "email": admin.email})


@admin_api_bp.get("/dashboard")
def api_dashboard():
    """Numbers for the dashboard and the 5 newest complaints."""
    counts = db.session.execute(
        select(Status.name, func.count(Complaint.id))
        .outerjoin(Complaint, Complaint.status_id == Status.id)
        .group_by(Status.id)
        .order_by(Status.sort_order)
    ).all()
    total = sum(count for _, count in counts)
    assigned = db.session.scalar(
        select(func.count())
        .select_from(Assignment)
        .where(Assignment.unassigned_at.is_(None))
    )
    return jsonify(
        total=total,
        by_status={name: count for name, count in counts},
        # A complaint has at most one current assignment (database rule).
        unassigned=total - assigned,
        staff=db.session.scalar(
            select(func.count()).select_from(User).where(User.role == "Staff")
        ),
        latest=_complaint_rows(limit=5),
    )


# ---------------------------------------------------------------------------
# 2A. List of complaints: search, filters and sorting
# ---------------------------------------------------------------------------
@admin_api_bp.get("/complaint-options")
def api_complaint_options():
    """Lists for the filters on the complaints page."""
    departments = db.session.scalars(select(Department).order_by(Department.name))
    categories = db.session.scalars(
        select(Category).order_by(
            case((Category.name == "Other", 1), else_=0),  # "Other" last
            Category.name,
        )
    )
    statuses = db.session.scalars(select(Status.name).order_by(Status.sort_order))
    return jsonify(
        departments=[{"id": d.id, "name": d.name} for d in departments],
        categories=[
            {"id": c.id, "name": c.name, "department_id": c.department_id}
            for c in categories
        ],
        statuses=list(statuses),
    )


SORT_ORDERS = {
    "newest": (Complaint.created_at.desc(), Complaint.id.desc()),
    "oldest": (Complaint.created_at, Complaint.id),
    "updated": (Complaint.updated_at.desc(), Complaint.id.desc()),
}


# The users table is used twice in one query: for the student and for the staff
# member of a complaint.
StudentUser = aliased(User)
StaffUser = aliased(User)


def _complaint_rows(rules=(), order=SORT_ORDERS["newest"], limit=None):
    """Complaints for a list (without description and history), in one query.

    Used by the complaints list and the dashboard.
    """
    rows = db.session.execute(
        select(
            Complaint.id,
            Complaint.title,
            Complaint.created_at,
            Complaint.updated_at,
            StudentUser.full_name.label("student_name"),
            Department.name.label("department"),
            Category.name.label("category"),
            Status.name.label("status"),
            StaffUser.full_name.label("assigned_to"),
        )
        .join(StudentUser, Complaint.student_id == StudentUser.id)
        .join(Category, Complaint.category_id == Category.id)
        .join(Department, Category.department_id == Department.id)
        .join(Status, Complaint.status_id == Status.id)
        # Outer joins: a complaint without a CURRENT assignment is kept.
        .outerjoin(
            Assignment,
            and_(
                Assignment.complaint_id == Complaint.id,
                Assignment.unassigned_at.is_(None),
            ),
        )
        .outerjoin(StaffUser, Assignment.staff_id == StaffUser.id)
        .where(*rules)
        .order_by(*order)
        .limit(limit)
    )
    return [
        {
            "id": row.id,
            "title": row.title,
            "student_name": row.student_name,
            "department": row.department,
            "category": row.category,
            "status": row.status,
            "assigned_to": row.assigned_to,
            "created_at": api_datetime(row.created_at),
            "updated_at": api_datetime(row.updated_at),
        }
        for row in rows
    ]


def _search_rule(text):
    """WHERE rule for the search box: number, title, student name or e-mail.

    "#2" finds exactly complaint 2. "2" also finds 12 and "Lab 2".
    """
    if text.startswith("#"):
        return Complaint.id == (_to_id(text[1:]) or 0)  # 0 is never used as an id
    # autoescape: % and _ are searched as ordinary characters.
    return or_(
        cast(Complaint.id, String).contains(text, autoescape=True),
        Complaint.title.icontains(text, autoescape=True),
        StudentUser.full_name.icontains(text, autoescape=True),
        StudentUser.email.icontains(text, autoescape=True),
    )


@admin_api_bp.get("/complaints")
def api_list_complaints():
    """Complaints of all departments, without their history.

    Optional, and combined with AND: ?q=  department=<id>  category=<id>
    status=<name>  assigned=yes|no  sort=newest|oldest|updated
    "total" is the number of complaints before filtering.
    """
    # PostgreSQL text cannot contain the invisible NUL character.
    args = {k: v.replace("\x00", "").strip() for k, v in request.args.items()}
    rules = []

    if args.get("q"):
        rules.append(_search_rule(args["q"]))
    for name, column in (
        ("department", Category.department_id),
        ("category", Complaint.category_id),
    ):
        if args.get(name):
            number = _to_id(args[name])
            if number is None:
                return jsonify(error=f"The {name} filter is not valid."), 400
            rules.append(column == number)
    if args.get("status"):
        rules.append(Status.name == args["status"])
    if args.get("assigned"):
        if args["assigned"] not in ("yes", "no"):
            return jsonify(error="The assignment filter is not valid."), 400
        rules.append(
            Assignment.id.is_not(None)
            if args["assigned"] == "yes"
            else Assignment.id.is_(None)
        )
    order = SORT_ORDERS.get(args.get("sort") or "newest")
    if order is None:
        return jsonify(error="The sort order is not valid."), 400

    return jsonify(
        complaints=_complaint_rows(rules, order),
        total=db.session.scalar(select(func.count()).select_from(Complaint)),
    )


# ---------------------------------------------------------------------------
# 2B. One complaint
# ---------------------------------------------------------------------------
def _staff_with_workload(*rules):
    """(User, number of Open and In Progress complaints now assigned to them)
    for every Staff user that matches the rules, sorted by name."""
    active_complaints = (
        select(func.count())
        .select_from(Assignment)
        .join(Complaint, Assignment.complaint_id == Complaint.id)
        .join(Status, Complaint.status_id == Status.id)
        .where(
            Assignment.staff_id == User.id,
            Assignment.unassigned_at.is_(None),
            Status.name.in_(("Open", "In Progress")),
        )
        .scalar_subquery()
    )
    return db.session.execute(
        select(User, active_complaints)
        .where(User.role == "Staff", *rules)
        .options(selectinload(User.department))
        .order_by(User.full_name, User.id)
    ).all()


def _eligible_staff(department_id):
    """Staff of the department who can log in, for the assignment form."""
    rows = _staff_with_workload(User.department_id == department_id)
    # If Firebase cannot be asked, everybody is listed. The check is repeated
    # when the complaint is assigned, and is strict there.
    inactive = inactive_firebase_uids(user.firebase_uid for user, _ in rows) or set()
    return [
        {"id": user.id, "full_name": user.full_name, "active_complaints": count}
        for user, count in rows
        if user.firebase_uid not in inactive
    ]


def _complaint_json(complaint_id):
    """Everything the details page shows, or None if it does not exist.

    Both histories are in time order, oldest first (see app/models.py).
    """
    if complaint_id > MAX_DB_INTEGER:
        return None
    complaint = db.session.scalar(
        select(Complaint)
        .where(Complaint.id == complaint_id)
        .options(
            selectinload(Complaint.assignments).selectinload(Assignment.staff),
            selectinload(Complaint.assignments).selectinload(Assignment.assigned_by),
            selectinload(Complaint.updates).selectinload(ComplaintUpdate.author),
        )
    )
    if complaint is None:
        return None

    current = next((a for a in complaint.assignments if a.unassigned_at is None), None)
    can_assign = complaint.status.name != "Closed"
    return {
        "id": complaint.id,
        "title": complaint.title,
        "description": complaint.description,
        "student": {
            "full_name": complaint.student.full_name,
            "email": complaint.student.email,
        },
        "department": complaint.category.department.name,
        "category": complaint.category.name,
        "status": complaint.status.name,
        "created_at": api_datetime(complaint.created_at),
        "updated_at": api_datetime(complaint.updated_at),
        "updates": [serialize_update(u) for u in complaint.updates],
        "assignments": [
            {
                "id": a.id,
                "staff_name": a.staff.full_name,
                # null when it was assigned with the assign-complaint command.
                "assigned_by": a.assigned_by.full_name if a.assigned_by else None,
                "assigned_at": api_datetime(a.assigned_at),
                "unassigned_at": api_datetime(a.unassigned_at),
            }
            for a in complaint.assignments
        ],
        "assigned_to": (
            {"id": current.staff_id, "full_name": current.staff.full_name}
            if current
            else None
        ),
        "can_assign": can_assign,
        "eligible_staff": (
            _eligible_staff(complaint.category.department_id) if can_assign else []
        ),
    }


@admin_api_bp.get("/complaints/<int:complaint_id>")
def api_get_complaint(complaint_id):
    """One complaint with its updates and its assignment history."""
    complaint = _complaint_json(complaint_id)
    if complaint is None:
        return jsonify(error="Complaint not found."), 404
    return jsonify(complaint=complaint)


# ---------------------------------------------------------------------------
# 2C. Assigning a complaint
# ---------------------------------------------------------------------------
@admin_api_bp.post("/complaints/<int:complaint_id>/assignments")
def api_assign_complaint(complaint_id):
    """Assign or reassign a complaint. Body: { "staff_id": 11 }.

    The rules (Staff only, same department, not closed, one current
    assignment, history kept) are in assign_complaint(), which is also used
    by the assign-complaint command. Everything else in the body is ignored.
    """
    body = request.get_json(silent=True)
    staff_id = _to_id(body.get("staff_id")) if isinstance(body, dict) else None
    if staff_id is None:
        return jsonify(error="Please choose a staff member."), 400

    # Only ids are read here. assign_complaint() reads the complaint itself,
    # after locking it, so it never decides on old data.
    if complaint_id > MAX_DB_INTEGER or not db.session.scalar(
        select(Complaint.id).where(Complaint.id == complaint_id)
    ):
        return jsonify(error="Complaint not found."), 404
    staff = db.session.get(User, staff_id)
    if staff is None or staff.role != "Staff":
        return jsonify(error="Complaints can only be assigned to a Staff user."), 400

    current_staff_id = db.session.scalar(
        select(Assignment.staff_id).where(
            Assignment.complaint_id == complaint_id, Assignment.unassigned_at.is_(None)
        )
    )
    if current_staff_id == staff.id:
        return jsonify(
            error=f"This complaint is already assigned to {staff.full_name}."
        ), 400

    inactive = inactive_firebase_uids([staff.firebase_uid])
    if inactive is None:
        return jsonify(
            error="The staff account could not be checked. Please try again later."
        ), 503
    if inactive:
        return jsonify(
            error=f"The account of {staff.full_name} is disabled or deleted, so this "
            "person cannot log in."
        ), 400

    try:
        assign_complaint(complaint_id, staff, assigned_by=g.current_admin)
    except AssignmentError as error:  # nothing was saved
        return jsonify(error=str(error)), 400
    return jsonify(complaint=_complaint_json(complaint_id)), 201


# ---------------------------------------------------------------------------
# 2D. Staff
# ---------------------------------------------------------------------------
def _staff_json(user, active_complaints, inactive):
    """inactive: the result of inactive_firebase_uids(), None = not known."""
    if inactive is None:
        account = "Unknown"
    else:
        account = "Disabled" if user.firebase_uid in inactive else "Active"
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "department": {"id": user.department.id, "name": user.department.name},
        "account": account,
        "active_complaints": active_complaints,
        "created_at": api_datetime(user.created_at),
    }


@admin_api_bp.get("/staff")
def api_list_staff():
    """Every staff member, and the departments for the filter. The page
    searches and filters this short list in the browser."""
    rows = _staff_with_workload()
    inactive = inactive_firebase_uids(user.firebase_uid for user, _ in rows)
    departments = db.session.scalars(select(Department).order_by(Department.name))
    return jsonify(
        staff=[_staff_json(user, count, inactive) for user, count in rows],
        departments=[{"id": d.id, "name": d.name} for d in departments],
    )


def _staff_detail_json(staff_id):
    """One staff member with all complaints they work or worked on, or None
    if there is no STAFF user with this id."""
    if staff_id > MAX_DB_INTEGER:
        return None
    row = next(iter(_staff_with_workload(User.id == staff_id)), None)
    if row is None:
        return None
    user, active_complaints = row

    assignments = db.session.scalars(
        select(Assignment)
        .where(Assignment.staff_id == user.id)
        .options(
            selectinload(Assignment.complaint).selectinload(Complaint.status),
            selectinload(Assignment.assigned_by),
        )
        .order_by(Assignment.assigned_at.desc(), Assignment.id.desc())
    )
    data = _staff_json(
        user, active_complaints, inactive_firebase_uids([user.firebase_uid])
    )
    data["assignments"] = [
        {
            "id": a.id,
            "complaint_id": a.complaint_id,
            "title": a.complaint.title,
            "status": a.complaint.status.name,
            "assigned_by": a.assigned_by.full_name if a.assigned_by else None,
            "assigned_at": api_datetime(a.assigned_at),
            "unassigned_at": api_datetime(a.unassigned_at),
        }
        for a in assignments
    ]
    departments = db.session.scalars(select(Department).order_by(Department.name))
    data["departments"] = [{"id": d.id, "name": d.name} for d in departments]
    return data


@admin_api_bp.get("/staff/<int:staff_id>")
def api_get_staff(staff_id):
    """One staff member: details, workload and assignments, newest first."""
    staff = _staff_detail_json(staff_id)
    if staff is None:
        return jsonify(error="Staff member not found."), 404
    return jsonify(staff=staff)


@admin_api_bp.patch("/staff/<int:staff_id>")
def api_update_staff(staff_id):
    """Correct a staff member's name and department.

    Body: { "full_name": "...", "department_id": 1 }. Everything else (role,
    e-mail, ...) is ignored. The department can only change when no complaint
    that is still running is assigned to this person, because complaints must
    stay with staff of their own department.
    """
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    name = body.get("full_name")
    name = " ".join(name.replace("\x00", "").split()) if isinstance(name, str) else ""
    department_id = _to_id(body.get("department_id"))

    errors = {}
    if not _has_letter(name):
        errors["full_name"] = "Please enter the name."
    elif len(name) > NAME_MAX:
        errors["full_name"] = f"The name must be {NAME_MAX} characters or fewer."
    if department_id is None or db.session.get(Department, department_id) is None:
        errors["department_id"] = "Please choose a department."
    if errors:
        return jsonify(error="Please correct the form.", errors=errors), 400

    # Lock the user: assign_complaint() locks the same row, so no complaint
    # can be assigned to this person while the department is changing.
    staff = None
    if staff_id <= MAX_DB_INTEGER:
        staff = db.session.scalar(
            select(User)
            .where(User.id == staff_id, User.role == "Staff")
            .with_for_update()
        )
    if staff is None:
        return jsonify(error="Staff member not found."), 404

    if staff.department_id != department_id:
        running = db.session.scalar(
            select(func.count())
            .select_from(Assignment)
            .join(Complaint, Assignment.complaint_id == Complaint.id)
            .join(Status, Complaint.status_id == Status.id)
            .where(
                Assignment.staff_id == staff.id,
                Assignment.unassigned_at.is_(None),
                Status.name != "Closed",
            )
        )
        if running:
            db.session.rollback()  # also releases the lock
            return jsonify(errors={"department_id": (
                "The department cannot be changed while complaints that are not "
                f"closed are assigned to this person ({running}). Please "
                "reassign them first."
            )}, error="The department was not changed."), 409
        staff.department_id = department_id
    staff.full_name = name
    db.session.commit()
    return jsonify(staff=_staff_detail_json(staff_id))


@admin_api_bp.errorhandler(SQLAlchemyError)
def handle_database_error(error):
    """Any database error in the Admin API: undo the transaction, log the
    details on the server, and send only a general message to the browser."""
    db.session.rollback()
    current_app.logger.exception("Admin API database error: %s", error)
    return jsonify(error="Sorry, something went wrong. Please try again later."), 500
