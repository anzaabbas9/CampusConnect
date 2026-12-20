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

from sqlalchemy import event, func, select
from sqlalchemy.exc import OperationalError

from app import create_app
from app.extensions import db
from app.models import Category, Department
from app.seed import INITIAL_DEPARTMENTS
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

    def add_department(self, name, *category_names):
        department = Department(name=name)
        db.session.add(department)
        for cat_name in category_names:
            db.session.add(Category(name=cat_name, department=department))
        db.session.commit()
        return department

    def assert_running_again_changes_nothing(self):
        before = self.snapshot()
        result = self.run_command()
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Nothing was changed", result.output)
        self.assertNotIn("Done", result.output)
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
        self.assertIn("Department Computer Science: Lab equipment issue, ", result.output)
        self.assertIn("Done: 5 departments and 21 categories created.", result.output)

    def test_each_department_gets_its_own_other_category(self):
        self.run_command()
        for dept_name, _ in INITIAL_DEPARTMENTS:
            self.assertIn("Other", self.structure_in_db()[dept_name], dept_name)

    # ---------- Running again: nothing is ever added or changed ----------

    def test_second_run_changes_nothing(self):
        self.run_command()
        self.assert_running_again_changes_nothing()

    def test_renamed_department_does_not_come_back_under_its_old_name(self):
        self.run_command()
        db.session.scalar(
            select(Department).where(Department.name == "Computer Science")
        ).name = "Computing"
        db.session.commit()

        self.assert_running_again_changes_nothing()
        self.assertNotIn("Computer Science", self.structure_in_db())
        self.assertEqual(self.count(Department), PLANNED_DEPARTMENT_COUNT)

    def test_renamed_category_does_not_come_back_under_its_old_name(self):
        self.run_command()
        db.session.scalar(
            select(Category).where(Category.name == "Result issue")
        ).name = "Marks or result"
        db.session.commit()

        self.assert_running_again_changes_nothing()
        self.assertNotIn("Result issue", self.structure_in_db()["Examination Office"])
        self.assertEqual(self.count(Category), PLANNED_CATEGORY_COUNT)

    def test_departments_of_an_admin_are_left_alone(self):
        """One department is enough: the database is not empty any more."""
        self.add_department("Library", "Other")
        self.assert_running_again_changes_nothing()

    # ---------- All or nothing ----------

    def test_failure_halfway_saves_nothing(self):
        def fail(_mapper, _connection, category):
            if category.name == "Room maintenance":  # in the last department
                raise OperationalError("INSERT", {}, Exception("connection lost"))

        event.listen(Category, "before_insert", fail)
        self.addCleanup(event.remove, Category, "before_insert", fail)
        result = self.run_command()

        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("No changes were saved", result.output)
        self.assertEqual(self.snapshot(), ([], []))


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
