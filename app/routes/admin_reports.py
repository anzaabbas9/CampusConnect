"""
app/routes/admin_reports.py

Purpose: The Reports page of the Admin Module. It only reads data.

       /admin/reports                                  -> page: dates and tables
       GET /api/admin/reports?from=<date>&to=<date>    -> the numbers

The period is about the day on which a complaint was SUBMITTED. The status is
always the CURRENT one. Both dates are optional, are included in the period
and look like 2026-12-20.

These routes belong to the two Admin blueprints of app/routes/admin.py. So
require_logged_in_admin() also runs before every request here: 401 without a
login, 403 for everybody who is not an Admin.
"""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import jsonify, request
from sqlalchemy import and_, distinct, func, select
from sqlalchemy.orm import aliased

from app.extensions import db
from app.models import Assignment, Category, Complaint, ComplaintUpdate, Department, Status
from app.routes.admin import admin_api_bp, admin_bp, render_admin_page

# A day in a report starts and ends at midnight in Pakistan.
REPORT_TIMEZONE = ZoneInfo("Asia/Karachi")

# The four statuses of the database, in the order of the workflow.
STATUSES = ("Open", "In Progress", "Resolved", "Closed")

SECONDS_PER_DAY = 24 * 60 * 60


@admin_bp.get("/reports")
def reports():
    """Summary, complaints by department and complaints by category."""
    return render_admin_page("admin_reports.html", active_page="reports")


# ---------------------------------------------------------------------------
# The period
# ---------------------------------------------------------------------------
def _read_day(name):
    """Returns (midnight at the start of that day, error message). Without a
    date in the address, both are None."""
    text = request.args.get(name, "").strip()
    if not text:
        return None, None
    try:
        day = datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        day = None
    if day is None or not 2000 <= day.year <= 2100:
        return None, f'The "{name.capitalize()}" date is not valid.'
    return day.replace(tzinfo=REPORT_TIMEZONE), None


def _period_rules(first_day, last_day):
    """WHERE rules for complaints submitted in the period. The database stores
    UTC, so midnight in Pakistan is converted to UTC first."""
    rules = []
    if first_day:
        rules.append(Complaint.created_at >= first_day.astimezone(timezone.utc))
    if last_day:
        day_after = last_day + timedelta(days=1)  # so the last day is included
        rules.append(Complaint.created_at < day_after.astimezone(timezone.utc))
    return rules


# ---------------------------------------------------------------------------
# The numbers
# ---------------------------------------------------------------------------
def _no_complaints():
    return {"total": 0, "by_status": dict.fromkeys(STATUSES, 0), "unassigned": 0}


def _count_complaints(rules):
    """Returns (summary, departments, categories).

    One query counts the complaints per category and status. The summary and
    both tables are added up from its result, so they always fit together.
    """
    rows = db.session.execute(
        select(
            Department.id.label("department_id"),
            Department.name.label("department"),
            Category.name.label("category"),
            Status.name.label("status"),
            # DISTINCT: a complaint is counted once, however many rows of the
            # assignment history belong to it.
            func.count(distinct(Complaint.id)).label("complaints"),
            func.count(distinct(Assignment.complaint_id)).label("assigned"),
        )
        .select_from(Department)
        # Outer joins: departments without complaints stay in the list. That
        # is also why the period is a rule of the join, not of a WHERE.
        .outerjoin(Category, Category.department_id == Department.id)
        .outerjoin(Complaint, and_(Complaint.category_id == Category.id, *rules))
        .outerjoin(Status, Complaint.status_id == Status.id)
        # Only the CURRENT assignment, not the earlier ones.
        .outerjoin(
            Assignment,
            and_(
                Assignment.complaint_id == Complaint.id,
                Assignment.unassigned_at.is_(None),
            ),
        )
        .group_by(Department.id, Department.name, Category.id, Category.name, Status.name)
        .order_by(Department.name, Category.name)
    )

    summary = _no_complaints()
    departments = {}  # department id -> its row of the table
    categories = {}  # (department id, category name) -> its row of the table
    for row in rows:
        department = departments.setdefault(
            row.department_id, {"name": row.department, **_no_complaints()}
        )
        if row.complaints == 0:
            continue
        for numbers in (summary, department):
            numbers["total"] += row.complaints
            numbers["by_status"][row.status] += row.complaints
            numbers["unassigned"] += row.complaints - row.assigned
        category = categories.setdefault(
            (row.department_id, row.category),
            {"name": row.category, "department": row.department, "total": 0},
        )
        category["total"] += row.complaints

    # Highest number first. Equal numbers keep the order of the query.
    by_total = sorted(categories.values(), key=lambda c: c["total"], reverse=True)
    return summary, list(departments.values()), by_total


def _resolution_time(rules):
    """Returns (average number of days or None, number of complaints).

    From the submission to the LATEST change to "Resolved", for complaints
    that are Resolved or Closed now. A reopened complaint counts again when it
    has been resolved again.
    """
    new_status = aliased(Status)
    rows = db.session.execute(
        select(Complaint.created_at, func.max(ComplaintUpdate.created_at).label("resolved_at"))
        .join(Status, Complaint.status_id == Status.id)
        .join(ComplaintUpdate, ComplaintUpdate.complaint_id == Complaint.id)
        .join(new_status, ComplaintUpdate.new_status_id == new_status.id)
        .where(
            Status.name.in_(("Resolved", "Closed")), new_status.name == "Resolved", *rules
        )
        .group_by(Complaint.id, Complaint.created_at)  # one row per complaint
    ).all()
    if not rows:
        return None, 0
    seconds = sum((row.resolved_at - row.created_at).total_seconds() for row in rows)
    return round(seconds / len(rows) / SECONDS_PER_DAY, 1), len(rows)


@admin_api_bp.get("/reports")
def api_report():
    """The report for a period. Without dates: all complaints."""
    first_day, first_error = _read_day("from")
    last_day, last_error = _read_day("to")
    error = first_error or last_error
    if not error and first_day and last_day and first_day > last_day:
        error = 'The "From" date must not be after the "To" date.'
    if error:
        return jsonify(error=error), 400

    rules = _period_rules(first_day, last_day)
    summary, departments, categories = _count_complaints(rules)
    average_days, resolved = _resolution_time(rules)
    return jsonify(
        summary={**summary, "average_days": average_days, "resolved": resolved},
        departments=departments,
        categories=categories,
    )
