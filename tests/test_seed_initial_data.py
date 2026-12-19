"""
tests/test_seed_initial_data.py

Purpose: Automated tests for the "flask --app run.py seed-initial-data"
command (app/seed.py), which inserts the starting departments and categories.

Run from the project root, inside the activated virtual environment:
    python -m pytest

These tests do NOT touch the real PostgreSQL database. Each test uses a new,
empty SQLite database that lives only in memory and disappears when the test
ends. Only the departments and categories tables are created in it, from the
models, so the tests check the same table definitions (names, UNIQUE rules,
foreign key) that the migration created in PostgreSQL.
"""

import unittest

from sqlalchemy import func, select

from app import create_app
from app.extensions import db
from app.models import Category, Department
from app.seed import INITIAL_DEPARTMENTS, InitialDataSeedError, seed_initial_data
from config import Config

PLANNED_DEPARTMENT_COUNT = len(INITIAL_DEPARTMENTS)  # 5
PLANNED_CATEGORY_COUNT = sum(len(cats) for _, cats in INITIAL_DEPARTMENTS)  # 21


class SeedTestConfig(Config):
    """Settings for these tests only (independent of the real .env file)."""

    TESTING = True
    SECRET_KEY = "test-secret-key"
    # "sqlite://" = a temporary database in memory, never the real one.
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    # The PostgreSQL-only options in Config (connect_timeout) do not apply.
    SQLALCHEMY_ENGINE_OPTIONS = {}
    # Never load real Firebase credentials in tests.
    FIREBASE_CREDENTIALS_PATH = None


class SeedInitialDataTest(unittest.TestCase):

    def setUp(self):
        self.app = create_app(SeedTestConfig)
        self.context = self.app.app_context()
        self.context.push()
        # Create ONLY these two tables, in the in-memory test database.
        Department.__table__.create(db.engine)
        Category.__table__.create(db.engine)
        self.runner = self.app.test_cli_runner()

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()  # the in-memory database is thrown away here
        self.context.pop()

    # ---------- Helpers ----------

    def run_command(self):
        return self.runner.invoke(args=["seed-initial-data"])

    def structure_in_db(self):
        """{department name: set of its category names} for every row."""
        db.session.expire_all()  # read fresh values, not cached ones
        structure = {d.name: set() for d in db.session.scalars(select(Department))}
        rows = db.session.execute(
            select(Department.name, Category.name).join(
                Category, Category.department_id == Department.id
            )
        )
        for dept_name, cat_name in rows:
            structure[dept_name].add(cat_name)
        return structure

    def snapshot(self):
        """Every row with its id, to prove nothing was changed or deleted."""
        db.session.expire_all()
        departments = sorted((d.id, d.name) for d in db.session.scalars(select(Department)))
        categories = sorted(
            (c.id, c.name, c.department_id) for c in db.session.scalars(select(Category))
        )
        return departments, categories

    def count(self, model):
        return db.session.scalar(select(func.count()).select_from(model))

    def add_department(self, name, *category_names, dept_id=None):
        department = Department(id=dept_id, name=name)
        db.session.add(department)
        for cat_name in category_names:
            db.session.add(Category(name=cat_name, department=department))
        db.session.commit()
        return department

    def assert_stopped_without_changes(self, result, before):
        self.assertNotEqual(result.exit_code, 0, result.output)
        self.assertIn("No changes were saved", result.output)
        self.assertEqual(self.snapshot(), before)

    # ---------- First run ----------

    def test_command_is_registered(self):
        self.assertIn("seed-initial-data", self.app.cli.list_commands(None))

    def test_first_run_creates_all_departments_and_categories(self):
        result = self.run_command()

        self.assertEqual(result.exit_code, 0, result.output)
        expected = {dept: set(cats) for dept, cats in INITIAL_DEPARTMENTS}
        self.assertEqual(self.structure_in_db(), expected)
        self.assertEqual(self.count(Department), PLANNED_DEPARTMENT_COUNT)
        self.assertEqual(self.count(Category), PLANNED_CATEGORY_COUNT)
        self.assertIn("Department Computer Science: created", result.output)
        self.assertIn("Category Transcript or certificate issue: created",
                      result.output)
        self.assertIn(
            "Done: departments 5 created, 0 already existed; "
            "categories 21 created, 0 already existed.",
            result.output,
        )

    def test_each_department_gets_its_own_other_category(self):
        self.run_command()
        for dept_name, _ in INITIAL_DEPARTMENTS:
            self.assertIn("Other", self.structure_in_db()[dept_name], dept_name)

    # ---------- Running again ----------

    def test_second_run_creates_no_duplicates_and_changes_nothing(self):
        self.run_command()
        before = self.snapshot()

        result = self.run_command()

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.snapshot(), before)
        self.assertNotIn(": created", result.output)
        self.assertIn(
            "Done: departments 0 created, 5 already existed; "
            "categories 0 created, 21 already existed.",
            result.output,
        )

    # ---------- Partial existing data ----------

    def test_partial_data_only_missing_records_are_inserted(self):
        # Unusual ids, to prove records are matched by name, not by id.
        self.add_department("Computer Science", "Lab equipment issue", "Other",
                            dept_id=40)
        self.add_department("Hostel Management", dept_id=9)  # no categories yet
        before_departments, before_categories = self.snapshot()

        result = self.run_command()

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.count(Department), PLANNED_DEPARTMENT_COUNT)
        self.assertEqual(self.count(Category), PLANNED_CATEGORY_COUNT)
        # The rows that were already there are unchanged (same ids/values).
        after_departments, after_categories = self.snapshot()
        self.assertTrue(set(before_departments) <= set(after_departments))
        self.assertTrue(set(before_categories) <= set(after_categories))
        # Missing categories were added to the EXISTING departments.
        structure = self.structure_in_db()
        self.assertEqual(len(structure["Computer Science"]), 4)
        self.assertEqual(len(structure["Hostel Management"]), 4)
        self.assertIn("Department Computer Science: already exists", result.output)
        self.assertIn("Category Lab equipment issue: already exists", result.output)
        self.assertIn("Category Classroom issue: created", result.output)
        self.assertIn("Department Hostel Management: already exists", result.output)
        self.assertIn(
            "Done: departments 3 created, 2 already existed; "
            "categories 19 created, 2 already existed.",
            result.output,
        )

    def test_extra_records_not_in_the_plan_are_left_alone(self):
        self.add_department("Library", "Book request")
        self.add_department("Administration", "Parking permit")

        result = self.run_command()

        self.assertEqual(result.exit_code, 0, result.output)
        structure = self.structure_in_db()
        self.assertEqual(structure["Library"], {"Book request"})
        self.assertIn("Parking permit", structure["Administration"])
        self.assertEqual(len(structure["Administration"]), 5)  # 4 planned + 1

    # ---------- Conflicting data: reported, rolled back ----------

    def test_department_spelled_differently_is_a_conflict(self):
        self.add_department("computer  science", "Other")
        before = self.snapshot()

        result = self.run_command()

        self.assert_stopped_without_changes(result, before)
        self.assertIn(
            "Department 'computer  science' already exists and differs from "
            "the planned department 'Computer Science'",
            result.output,
        )

    def test_category_spelled_differently_is_a_conflict(self):
        self.add_department("Examination Office", "result issue")
        before = self.snapshot()

        result = self.run_command()

        self.assert_stopped_without_changes(result, before)
        self.assertIn(
            "Category 'result issue' in department 'Examination Office' "
            "differs from the planned category 'Result issue'",
            result.output,
        )

    def test_category_in_wrong_department_is_a_conflict(self):
        self.add_department("Administration", "Fee payment issue")
        before = self.snapshot()

        result = self.run_command()

        self.assert_stopped_without_changes(result, before)
        self.assertIn(
            "Category 'Fee payment issue' already exists in department "
            "'Administration', but the starting structure puts "
            "'Fee payment issue' in 'Accounts & Finance'.",
            result.output,
        )

    def test_all_conflicts_are_reported_together(self):
        self.add_department("HOSTEL MANAGEMENT")
        self.add_department("Computer Science", "Student ID card")
        before = self.snapshot()

        with self.assertRaises(InitialDataSeedError) as caught:
            seed_initial_data()

        self.assertEqual(len(caught.exception.problems), 2)
        self.assertEqual(self.snapshot(), before)


class SeedInitialDataDatabaseErrorTest(unittest.TestCase):
    """A database that was never migrated: the tables do not exist."""

    def setUp(self):
        self.app = create_app(SeedTestConfig)
        self.context = self.app.app_context()
        self.context.push()
        # Deliberately NO tables are created here.
        self.runner = self.app.test_cli_runner()

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.context.pop()

    def test_database_error_is_reported_and_rolled_back(self):
        result = self.runner.invoke(args=["seed-initial-data"])

        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("Database error", result.output)
        self.assertIn("No changes were saved", result.output)


if __name__ == "__main__":
    unittest.main()
