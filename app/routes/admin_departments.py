"""
app/routes/admin_departments.py

Purpose: Departments and their complaint categories, for the Admin Module.

       /admin/departments                              -> page: list and forms
       GET   /api/admin/departments                    -> all departments
       POST  /api/admin/departments                    -> add a department
       PATCH /api/admin/departments/<id>               -> rename a department
       POST  /api/admin/departments/<id>/categories    -> add a category
       PATCH /api/admin/categories/<id>                -> rename a category

Nothing can be deleted here, and a category cannot move to another department:
complaints must stay with staff of their own department (app/assign.py).

A rename also changes what OLD complaints show, because a complaint stores the
number of its category, not the name. So the admin must confirm how many
records are affected, and the server checks those numbers again.

These routes belong to the two Admin blueprints of app/routes/admin.py. So
require_logged_in_admin() also runs before every request here: 401 without a
login, 403 for everybody who is not an Admin.
"""

from flask import current_app, g, jsonify, request
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import Category, Complaint, Department, User
from app.routes.admin import (
    NAME_MAX,
    admin_api_bp,
    admin_bp,
    check_name,
    render_admin_page,
)

# Every department has this category. It is always shown last in the lists,
# which find it by its name, so it cannot be renamed.
OTHER = "Other"


@admin_bp.get("/departments")
def department_list():
    """All departments with their categories, and the forms."""
    return render_admin_page(
        "admin_departments.html", active_page="departments", name_max=NAME_MAX
    )


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def _departments_json():
    """Every department and category, and how many records use them."""
    staff = dict(db.session.execute(
        select(User.department_id, func.count()).group_by(User.department_id)
    ).all())
    complaints = dict(db.session.execute(
        select(Complaint.category_id, func.count()).group_by(Complaint.category_id)
    ).all())
    departments = db.session.scalars(
        select(Department)
        .options(selectinload(Department.categories))
        .order_by(Department.name)
    )
    return [
        {
            "id": department.id,
            "name": department.name,
            "staff": staff.get(department.id, 0),
            "complaints": sum(complaints.get(c.id, 0) for c in department.categories),
            "categories": [
                {
                    "id": c.id,
                    "name": c.name,
                    "complaints": complaints.get(c.id, 0),
                    "can_rename": c.name != OTHER,
                }
                for c in sorted(
                    department.categories, key=lambda c: (c.name == OTHER, c.name.lower())
                )
            ],
        }
        for department in departments
    ]


@admin_api_bp.get("/departments")
def api_list_departments():
    """All departments with their categories."""
    return jsonify(departments=_departments_json())


# ---------------------------------------------------------------------------
# Changing
# ---------------------------------------------------------------------------
def _read_form():
    """Returns (cleaned name, the numbers the admin confirmed, error message)."""
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    name, error = check_name(body.get("name"))
    return name, body.get("confirmed"), error


def _lock_and_read():
    """Lock the departments until the transaction ends, then read everything.

    Every change below starts here, so two admins cannot add the same name at
    the same moment: the second one waits, and then sees the new name.
    (key_share=True: creating staff users does not have to wait.)
    """
    db.session.execute(
        select(Department.id).order_by(Department.id).with_for_update(key_share=True)
    )
    return _departments_json()


def _refuse(status_code, error, **more):
    """Nothing is changed: release the lock and tell the browser why."""
    db.session.rollback()
    return jsonify(error=error, **more), status_code


def _name_error(message, status_code=400):
    return _refuse(status_code, message, errors={"name": message})


def _find(items, item_id):
    return next((item for item in items if item["id"] == item_id), None)


def _same_name(items, name, except_id=None):
    """The other item with this name, or None. Capital letters and extra
    spaces make no difference: "library" is the same name as "Library"."""
    def key(text):
        return " ".join(text.split()).casefold()

    return next(
        (i for i in items if i["id"] != except_id and key(i["name"]) == key(name)), None
    )


def _log(text, *values):
    current_app.logger.info("Admin %s " + text, g.current_admin.id, *values)


@admin_api_bp.post("/departments")
def api_add_department():
    """Add a department. Body: { "name": "..." }.

    It gets the category "Other" in the SAME transaction. So either both are
    saved or nothing, and there is never a department without a category.
    """
    name, _, error = _read_form()
    if error:
        return _name_error(error)
    taken = _same_name(_lock_and_read(), name)
    if taken:
        return _name_error(f'There is already a department "{taken["name"]}".', 409)

    department = Department(name=name, categories=[Category(name=OTHER)])
    db.session.add(department)
    db.session.commit()  # errors are handled by handle_database_error() in admin.py
    _log("added department %s (%r).", department.id, name)
    return jsonify(department={"id": department.id, "name": name}), 201


@admin_api_bp.patch("/departments/<int:department_id>")
def api_rename_department(department_id):
    """Rename a department.

    Body: { "name": "...", "confirmed": { "staff": 1, "categories": 4,
    "complaints": 2 } }. "confirmed" holds the numbers that the admin has seen
    and confirmed. If they are missing or not right (any more), nothing is
    changed, and the answer is 409 with the right numbers in "affected".
    """
    name, confirmed, error = _read_form()
    if error:
        return _name_error(error)
    departments = _lock_and_read()
    department = _find(departments, department_id)
    if department is None:
        return _refuse(404, "Department not found.")
    taken = _same_name(departments, name, except_id=department_id)
    if taken:
        return _name_error(f'There is already a department "{taken["name"]}".', 409)

    affected = {
        "staff": department["staff"],
        "categories": len(department["categories"]),
        "complaints": department["complaints"],
    }
    return _rename(Department, department, name, confirmed, affected)


@admin_api_bp.post("/departments/<int:department_id>/categories")
def api_add_category(department_id):
    """Add a category to a department. Body: { "name": "..." }."""
    name, _, error = _read_form()
    if error:
        return _name_error(error)
    department = _find(_lock_and_read(), department_id)
    if department is None:
        return _refuse(404, "Department not found.")
    taken = _same_name(department["categories"], name)
    if taken:
        return _name_error(f'This department already has the category "{taken["name"]}".', 409)

    category = Category(name=name, department_id=department_id)
    db.session.add(category)
    db.session.commit()
    _log("added category %s (%r) to department %s.", category.id, name, department_id)
    return jsonify(category={"id": category.id, "name": name}), 201


@admin_api_bp.patch("/categories/<int:category_id>")
def api_rename_category(category_id):
    """Rename a category. Its department cannot change.

    Body: { "name": "...", "confirmed": { "complaints": 2 } }, with the same
    meaning of "confirmed" as for a department.
    """
    name, confirmed, error = _read_form()
    if error:
        return _name_error(error)
    for department in _lock_and_read():
        category = _find(department["categories"], category_id)
        if category:
            break
    else:
        return _refuse(404, "Category not found.")
    if not category["can_rename"]:
        return _name_error(f'The category "{OTHER}" cannot be renamed.', 409)
    taken = _same_name(department["categories"], name, except_id=category_id)
    if taken:
        return _name_error(f'This department already has the category "{taken["name"]}".', 409)
    return _rename(Category, category, name, confirmed, {"complaints": category["complaints"]})


def _rename(model, item, name, confirmed, affected):
    """Save the new name, if the admin has confirmed the right numbers."""
    kind = model.__name__.lower()  # "department" or "category"
    if name != item["name"]:
        if confirmed != affected:
            return _refuse(
                409,
                "Nothing was changed. Please check how many records are affected and try again.",
                affected=affected,
            )
        db.session.get(model, item["id"]).name = name
        db.session.commit()
        _log("renamed " + kind + " %s (%r -> %r).", item["id"], item["name"], name)
    else:
        db.session.rollback()  # nothing to change: only release the lock
    return jsonify({kind: {"id": item["id"], "name": name}})
