"""
app/seed.py

Purpose: Inserts the starting data the app needs. There are two commands:

    flask --app run.py seed-statuses       the four complaint statuses
    flask --app run.py seed-initial-data   the starting departments and
                                           their complaint categories

Run them from the project root, inside the activated virtual environment.

Both commands are safe to run as many times as you like:
- Records are looked up by NAME, never by a hard-coded id.
- Only missing records are inserted, so duplicates are never created.
- Existing records are checked, and NEVER changed or deleted.
- Everything happens in ONE transaction. If any problem is found, nothing is
  saved (rollback) and the command stops with a clear error.

This file never creates tables (no db.create_all()). The tables come from
Flask-Migrate ("flask db upgrade").
"""

from collections import Counter

import click
from flask.cli import with_appcontext
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import Category, Department, Status


# ===========================================================================
# Shared helpers
# ===========================================================================
class SeedError(Exception):
    """Seeding stopped. Nothing was saved. `problems` lists what went wrong."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


def _run_in_transaction(work, error_class):
    """Run work() in one transaction: commit if it succeeds, else roll back.

    work() reads, checks and adds rows, and raises error_class if it finds a
    problem. Database errors are turned into error_class too, so the commands
    can show a clear message instead of a crash.
    """
    session = db.session
    try:
        result = work()
        session.commit()
        return result
    except SeedError:
        session.rollback()
        raise
    except SQLAlchemyError as exc:
        # Includes a duplicate-key error if two people run a command at the
        # same moment: the UNIQUE rules stop the duplicate, and we roll back.
        session.rollback()
        reason = getattr(exc, "orig", None) or exc
        raise error_class(
            [f"Database error ({type(exc).__name__}): {str(reason).strip()}"]
        ) from exc
    except Exception:
        session.rollback()
        raise


def _stop_with_problems(error):
    """Print every problem, then stop the command with an error exit code."""
    for problem in error.problems:
        click.echo(f"  PROBLEM: {problem}", err=True)
    raise click.ClickException(
        "Seeding stopped. No changes were saved (the transaction was "
        "rolled back). Fix the problem(s) above, then run the command again."
    )


def _outcome(created):
    return "created" if created else "already exists"


# ===========================================================================
# 1. Statuses
# ===========================================================================

# The four statuses, in workflow order: (name, sort_order).
# These must match the CHECK rules on the statuses table.
EXPECTED_STATUSES = (
    ("Open", 1),
    ("In Progress", 2),
    ("Resolved", 3),
    ("Closed", 4),
)


class StatusSeedError(SeedError):
    """Seeding the statuses stopped. Nothing was saved."""


def _find_status_problems(rows_by_name):
    """Compare the statuses in the database with EXPECTED_STATUSES.

    Returns a list of problem messages (empty when everything is correct).
    Missing statuses are NOT problems: they are simply inserted.
    """
    expected = dict(EXPECTED_STATUSES)
    problems = []

    # A status with the right name but the wrong sort_order.
    for name, sort_order in EXPECTED_STATUSES:
        row = rows_by_name.get(name)
        if row is not None and row.sort_order != sort_order:
            problems.append(
                f"Status '{name}' has sort_order {row.sort_order}, "
                f"expected {sort_order}."
            )

    # A status that is not one of the four (it could also block an insert
    # by taking one of the sort_order values 1-4).
    for name, row in rows_by_name.items():
        if name not in expected:
            problems.append(
                f"Unexpected status '{name}' (sort_order {row.sort_order}) "
                "found in the statuses table."
            )

    return problems


def _load_statuses():
    """Return {name: Status row} for every row in the statuses table."""
    return {row.name: row for row in db.session.scalars(select(Status))}


def seed_statuses():
    """Insert any missing statuses, in one transaction.

    Returns a list of (name, sort_order, created) tuples, one per expected
    status, in workflow order. created is True if the row was inserted now,
    False if it already existed.

    Raises StatusSeedError (after a rollback, so nothing is saved) if an
    existing status is wrong or the database reports an error.
    """

    def work():
        # 1. Read what is already there and check it before changing anything.
        rows_by_name = _load_statuses()
        problems = _find_status_problems(rows_by_name)
        if problems:
            raise StatusSeedError(problems)

        # 2. Insert only the statuses that are missing.
        results = []
        for name, sort_order in EXPECTED_STATUSES:
            created = name not in rows_by_name
            if created:
                db.session.add(Status(name=name, sort_order=sort_order))
            results.append((name, sort_order, created))

        # 3. Send the inserts to the database (still inside the transaction)
        #    and confirm all four statuses are now present and correct.
        db.session.flush()
        final = {name: row.sort_order for name, row in _load_statuses().items()}
        if final != dict(EXPECTED_STATUSES):
            raise StatusSeedError(
                [f"After inserting, the statuses table contains {final}, "
                 f"expected {dict(EXPECTED_STATUSES)}."]
            )
        return results

    return _run_in_transaction(work, StatusSeedError)


@click.command("seed-statuses")
@with_appcontext
def seed_statuses_command():
    """Insert the four complaint statuses if they are missing."""
    click.echo("Seeding complaint statuses...")

    try:
        results = seed_statuses()
    except StatusSeedError as error:
        _stop_with_problems(error)

    for name, sort_order, created in results:
        click.echo(f"  {name:<12} (sort_order {sort_order}): {_outcome(created)}")

    created_count = sum(1 for _, _, created in results if created)
    existing_count = len(results) - created_count
    click.echo(
        f"Done: {created_count} created, {existing_count} already existed. "
        f"All {len(results)} statuses are present and correct."
    )


# ===========================================================================
# 2. Departments and categories
# ===========================================================================

# The starting help-desk structure: (department name, its category names).
# Admins can add more departments and categories later; this command leaves
# any record that is not in this list alone.
INITIAL_DEPARTMENTS = (
    ("Computer Science", (
        "Lab equipment issue",
        "Software or internet issue",
        "Classroom issue",
        "Other",
    )),
    ("Administration", (
        "Student ID card",
        "General administration",
        "Classroom or facility issue",
        "Other",
    )),
    ("Accounts & Finance", (
        "Fee payment issue",
        "Fee voucher issue",
        "Scholarship issue",
        "Other",
    )),
    ("Examination Office", (
        "Result issue",
        "Date sheet issue",
        "Registration issue",
        "Transcript or certificate issue",
        "Other",
    )),
    ("Hostel Management", (
        "Room maintenance",
        "Electricity or water",
        "Hostel facilities",
        "Other",
    )),
)


class InitialDataSeedError(SeedError):
    """Seeding departments/categories stopped. Nothing was saved."""


def _same_name_key(name):
    """A version of a name for spotting near-duplicates.

    'Computer  science ' and 'Computer Science' give the same key, so the
    command notices them instead of inserting a second, almost identical row.
    """
    return " ".join(name.split()).casefold()


def _load_departments_and_categories():
    """Read both tables.

    Returns:
        departments: {department name: Department row}
        categories:  {(department name, category name): Category row}
    """
    departments = {row.name: row for row in db.session.scalars(select(Department))}
    rows = db.session.execute(
        select(Category, Department.name).join(
            Department, Category.department_id == Department.id
        )
    )
    categories = {(dept_name, cat.name): cat for cat, dept_name in rows}
    return departments, categories


def _find_initial_data_conflicts(departments, categories):
    """Compare the existing rows with INITIAL_DEPARTMENTS.

    Returns a list of conflict messages (empty when there are none).
    Missing records and extra records (not in the list) are NOT conflicts.

    A conflict is an existing record that clashes with the starting
    structure, so inserting the planned record would create a confusing
    near-duplicate:
      1. A department with the same name but different capitals/spaces.
      2. A category in the right department with the same name but
         different capitals/spaces.
      3. A category that the starting structure puts in ONE department
         (every name except "Other") but that already exists in a different
         department.
    """
    conflicts = []

    # Department name keys -> the real existing names.
    dept_by_key = {}
    for name in departments:
        dept_by_key.setdefault(_same_name_key(name), []).append(name)

    # Category name keys -> the departments where they already exist.
    cat_locations = {}
    for dept_name, cat_name in categories:
        cat_locations.setdefault(_same_name_key(cat_name), []).append(
            (dept_name, cat_name)
        )

    # Category names that belong to exactly one planned department.
    name_counts = Counter(
        _same_name_key(cat) for _, cats in INITIAL_DEPARTMENTS for cat in cats
    )

    for dept_name, category_names in INITIAL_DEPARTMENTS:
        # Rule 1: department spelled differently.
        if dept_name not in departments:
            for existing in dept_by_key.get(_same_name_key(dept_name), []):
                conflicts.append(
                    f"Department '{existing}' already exists and differs from "
                    f"the planned department '{dept_name}' only in capital "
                    "letters or spaces."
                )

        for cat_name in category_names:
            if (dept_name, cat_name) in categories:
                continue  # exact match: already exists, nothing to check
            key = _same_name_key(cat_name)
            for existing_dept, existing_cat in cat_locations.get(key, []):
                if existing_dept == dept_name:
                    # Rule 2: category spelled differently in its department.
                    conflicts.append(
                        f"Category '{existing_cat}' in department "
                        f"'{dept_name}' differs from the planned category "
                        f"'{cat_name}' only in capital letters or spaces."
                    )
                elif name_counts[key] == 1:
                    # Rule 3: category is in a different department.
                    conflicts.append(
                        f"Category '{existing_cat}' already exists in "
                        f"department '{existing_dept}', but the starting "
                        f"structure puts '{cat_name}' in '{dept_name}'."
                    )

    return conflicts


def seed_initial_data():
    """Insert any missing departments and categories, in one transaction.

    Returns a list with one entry per planned department, in order:
        (department name, department created?, [(category name, created?), ...])

    Raises InitialDataSeedError (after a rollback, so nothing is saved) if an
    existing record conflicts with INITIAL_DEPARTMENTS or the database
    reports an error.
    """

    def work():
        # 1. Read what is already there and check it before changing anything.
        departments, categories = _load_departments_and_categories()
        conflicts = _find_initial_data_conflicts(departments, categories)
        if conflicts:
            raise InitialDataSeedError(conflicts)

        # 2. Insert only the missing departments and categories.
        #    New categories are linked to their department object, so no
        #    department id is ever written by hand.
        results = []
        for dept_name, category_names in INITIAL_DEPARTMENTS:
            department = departments.get(dept_name)
            dept_created = department is None
            if dept_created:
                department = Department(name=dept_name)
                db.session.add(department)

            category_results = []
            for cat_name in category_names:
                cat_created = (dept_name, cat_name) not in categories
                if cat_created:
                    db.session.add(Category(name=cat_name, department=department))
                category_results.append((cat_name, cat_created))

            results.append((dept_name, dept_created, category_results))

        # 3. Send the inserts to the database (still inside the transaction)
        #    and confirm every planned department and category is present.
        db.session.flush()
        departments, categories = _load_departments_and_categories()
        missing = [
            f"'{cat_name}' in '{dept_name}'"
            for dept_name, category_names in INITIAL_DEPARTMENTS
            for cat_name in category_names
            if dept_name not in departments
            or (dept_name, cat_name) not in categories
        ]
        if missing:
            raise InitialDataSeedError(
                ["After inserting, these are still missing: " + ", ".join(missing)]
            )
        return results

    return _run_in_transaction(work, InitialDataSeedError)


@click.command("seed-initial-data")
@with_appcontext
def seed_initial_data_command():
    """Insert the starting departments and categories if they are missing."""
    click.echo("Seeding departments and categories...")

    try:
        results = seed_initial_data()
    except InitialDataSeedError as error:
        _stop_with_problems(error)

    counts = Counter()
    for dept_name, dept_created, category_results in results:
        click.echo(f"  Department {dept_name}: {_outcome(dept_created)}")
        counts["dept_created" if dept_created else "dept_existing"] += 1
        for cat_name, cat_created in category_results:
            click.echo(f"    Category {cat_name}: {_outcome(cat_created)}")
            counts["cat_created" if cat_created else "cat_existing"] += 1

    click.echo(
        f"Done: departments {counts['dept_created']} created, "
        f"{counts['dept_existing']} already existed; "
        f"categories {counts['cat_created']} created, "
        f"{counts['cat_existing']} already existed."
    )
