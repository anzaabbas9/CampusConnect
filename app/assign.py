"""
app/assign.py

Purpose: Assigns a complaint to a staff member.

It is used by the Admin Module (app/routes/admin.py), which passes the
logged-in admin as assigned_by, and by this command:

    flask --app run.py assign-complaint 2 sara@university.edu

Run it from the project root, inside the activated virtual environment.
Running it again with another staff member REASSIGNS the complaint: the old
assignment is kept as history, and the previous staff member loses access.

Rules (database/schema-design.md, Section 3.6 and D5):
- the assignee is a Staff user of the department the complaint belongs to;
- a Closed complaint cannot be assigned;
- the assignee's Firebase account must not be disabled or deleted (checked by
  the Admin route and by the command, before assign_complaint() is called);
- assigned_by, if given, is a Staff or Admin user.
"""

import click
from flask.cli import with_appcontext
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.firebase_auth import inactive_firebase_uids
from app.models import Assignment, Complaint, Status, User


class AssignmentError(Exception):
    """The complaint cannot be assigned. The message is safe to show."""


def assign_complaint(complaint_id, staff, assigned_by=None):
    """Make staff (a User) responsible for a complaint, in one transaction.

    Returns the current Assignment. If the complaint is already assigned to
    this staff member, nothing is changed and that assignment is returned.
    Raises AssignmentError (nothing saved) if a rule is broken.
    """
    try:
        assignment = _assign(complaint_id, staff, assigned_by)
        db.session.commit()
        return assignment
    except Exception:
        db.session.rollback()
        raise


def _assign(complaint_id, staff, assigned_by):
    # Lock the complaint row until the end of the transaction, so that two
    # people (or a status update) cannot change it at the same moment.
    complaint = db.session.scalar(
        select(Complaint).where(Complaint.id == complaint_id).with_for_update()
    )
    if complaint is None:
        raise AssignmentError(f"Complaint #{complaint_id} does not exist.")
    if complaint.status.name == "Closed":
        raise AssignmentError(f"Complaint #{complaint_id} is closed.")
    if staff is not None:
        # Read the staff member again and lock the row too, so that the
        # department cannot be changed while the complaint is being assigned.
        db.session.refresh(staff, with_for_update=True)
    if staff is None or staff.role != "Staff":
        raise AssignmentError("Complaints can only be assigned to a Staff user.")
    if staff.department_id != complaint.category.department_id:
        raise AssignmentError(
            f"{staff.full_name} works in {staff.department.name}, but complaint "
            f"#{complaint_id} belongs to {complaint.category.department.name}."
        )
    if assigned_by is not None and assigned_by.role not in ("Staff", "Admin"):
        raise AssignmentError("Only Staff or Admin users can assign complaints.")

    current = db.session.scalar(
        select(Assignment).where(
            Assignment.complaint_id == complaint.id, Assignment.unassigned_at.is_(None)
        )
    )
    if current is not None:
        if current.staff_id == staff.id:
            return current
        current.unassigned_at = func.now()
        # Save this first: the database allows only ONE current assignment.
        db.session.flush()

    assignment = Assignment(complaint=complaint, staff=staff, assigned_by=assigned_by)
    db.session.add(assignment)
    complaint.updated_at = func.now()
    return assignment


def count_open_assignments(user_id):
    """How many complaints that are not closed are assigned to this person now."""
    return db.session.scalar(
        select(func.count())
        .select_from(Assignment)
        .join(Complaint, Assignment.complaint_id == Complaint.id)
        .join(Status, Complaint.status_id == Status.id)
        .where(
            Assignment.staff_id == user_id,
            Assignment.unassigned_at.is_(None),
            Status.name != "Closed",
        )
    )


def department_locked(user_id):
    """Why this person's department cannot change now, or None if it can.

    Lock the user's row first: assign_complaint() locks the same row, so no
    complaint can be assigned to this person in the meantime.
    """
    count = count_open_assignments(user_id)
    if not count:
        return None
    return (
        "The department cannot be changed while complaints that are not closed are "
        f"assigned to this person ({count}). Please reassign them first."
    )


@click.command("assign-complaint")
@click.argument("complaint_id", type=int)
@click.argument("staff_email")
@with_appcontext
def assign_complaint_command(complaint_id, staff_email):
    """Assign COMPLAINT_ID to the staff member with STAFF_EMAIL."""
    email = staff_email.strip().lower()
    try:
        staff = db.session.scalar(select(User).where(func.lower(User.email) == email))
        if staff is None:
            raise AssignmentError(f"There is no user with the e-mail {email}.")
        inactive = inactive_firebase_uids([staff.firebase_uid])
        if inactive:
            raise AssignmentError(
                f"The account of {staff.full_name} is disabled or deleted in Firebase."
            )
        if inactive is None:
            click.echo("Warning: the account could not be checked in Firebase.", err=True)
        assignment = assign_complaint(complaint_id, staff)
    except AssignmentError as error:
        raise click.ClickException(f"{error} Nothing was changed.") from error
    except SQLAlchemyError as error:
        raise click.ClickException(
            f"Database error ({type(error).__name__}). Nothing was changed."
        ) from error
    click.echo(
        f"Complaint #{assignment.complaint_id} is assigned to "
        f"{assignment.staff.full_name} ({assignment.staff.department.name})."
    )
