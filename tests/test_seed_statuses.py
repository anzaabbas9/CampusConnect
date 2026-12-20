"""
tests/test_seed_statuses.py

Purpose: Automated tests for the "flask --app run.py seed-statuses" command
(app/seed.py).

Run from the project root, inside the activated virtual environment:
    python -m pytest

These tests do NOT touch the real PostgreSQL database. Each test uses a new,
empty SQLite database that lives only in memory and disappears when the test
ends. Only the statuses table is created in it, from the Status model, so the
tests check the same table definition (names, UNIQUE and CHECK rules) that the
migration created in PostgreSQL.
"""

import unittest

from sqlalchemy import func, select, text

from app import create_app
from app.extensions import db
from app.models import Status
from app.seed import EXPECTED_STATUSES, StatusSeedError, seed_statuses
from config import Config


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


class SeedStatusesTest(unittest.TestCase):

    def setUp(self):
        self.app = create_app(SeedTestConfig)
        self.context = self.app.app_context()
        self.context.push()
        # Create ONLY the statuses table, in the in-memory test database.
        Status.__table__.create(db.engine)
        self.runner = self.app.test_cli_runner()

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()  # the in-memory database is thrown away here
        self.context.pop()

    # ---------- Helpers ----------

    def run_command(self):
        return self.runner.invoke(args=["seed-statuses"])

    def statuses_in_db(self):
        """{name: sort_order} for every row in the statuses table."""
        db.session.expire_all()  # read fresh values, not cached ones
        return {s.name: s.sort_order for s in db.session.scalars(select(Status))}

    def row_count(self):
        return db.session.scalar(select(func.count()).select_from(Status))

    def insert_rows(self, *rows, ignore_check_rules=False):
        """Insert rows directly, to set up a starting state for a test.

        ignore_check_rules=True switches off the table's CHECK rules for the
        insert (SQLite only). That is the only way to create a "broken" row,
        such as a status with the wrong sort_order, to prove the command
        detects it.
        """
        if ignore_check_rules:
            db.session.execute(text("PRAGMA ignore_check_constraints = ON"))
        db.session.add_all(rows)
        db.session.commit()
        if ignore_check_rules:
            db.session.execute(text("PRAGMA ignore_check_constraints = OFF"))
            db.session.commit()

    # ---------- First run ----------

    def test_command_is_registered(self):
        self.assertIn("seed-statuses", self.app.cli.list_commands(None))

    def test_first_run_creates_all_four_statuses(self):
        result = self.run_command()

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.statuses_in_db(), dict(EXPECTED_STATUSES))
        for name, sort_order in EXPECTED_STATUSES:
            self.assertIn(f"{name:<12} (sort_order {sort_order}): created",
                          result.output)
        self.assertIn("Done: 4 created, 0 already existed.", result.output)

    # ---------- Running again ----------

    def test_second_run_creates_no_duplicates(self):
        self.run_command()
        result = self.run_command()

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.row_count(), 4)
        self.assertEqual(self.statuses_in_db(), dict(EXPECTED_STATUSES))
        self.assertEqual(result.output.count("already exists"), 4)
        self.assertNotIn(": created", result.output)
        self.assertIn("Done: 0 created, 4 already existed.", result.output)

    def test_only_missing_statuses_are_inserted(self):
        self.insert_rows(Status(name="Open", sort_order=1),
                         Status(name="Closed", sort_order=4))

        result = self.run_command()

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.row_count(), 4)
        self.assertIn("Open         (sort_order 1): already exists", result.output)
        self.assertIn("In Progress  (sort_order 2): created", result.output)
        self.assertIn("Resolved     (sort_order 3): created", result.output)
        self.assertIn("Closed       (sort_order 4): already exists", result.output)
        self.assertIn("Done: 2 created, 2 already existed.", result.output)

    def test_statuses_are_found_by_name_not_by_id(self):
        # Ids that are NOT 1-4, as could happen in another database.
        self.insert_rows(Status(id=50, name="Open", sort_order=1),
                         Status(id=7, name="In Progress", sort_order=2))

        result = self.run_command()

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.row_count(), 4)
        self.assertIn("Done: 2 created, 2 already existed.", result.output)
        # The existing rows were left exactly as they were.
        self.assertEqual(db.session.get(Status, 50).name, "Open")
        self.assertEqual(db.session.get(Status, 7).name, "In Progress")

    # ---------- Problems are detected and nothing is saved ----------

    def test_wrong_sort_order_is_detected_and_nothing_is_saved(self):
        self.insert_rows(Status(name="Open", sort_order=9),
                         ignore_check_rules=True)

        result = self.run_command()

        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("Status 'Open' has sort_order 9, expected 1.", result.output)
        self.assertIn("No changes were saved", result.output)
        # The missing statuses were NOT inserted, and the wrong row was NOT
        # changed or deleted: the database is exactly as before.
        self.assertEqual(self.statuses_in_db(), {"Open": 9})

    def test_wrong_sort_order_raises_error_from_function(self):
        self.insert_rows(Status(name="Resolved", sort_order=2),
                         ignore_check_rules=True)

        with self.assertRaises(StatusSeedError) as caught:
            seed_statuses()

        self.assertEqual(caught.exception.problems,
                         ["Status 'Resolved' has sort_order 2, expected 3."])
        self.assertEqual(self.statuses_in_db(), {"Resolved": 2})

    def test_unexpected_status_is_detected_and_nothing_is_saved(self):
        self.insert_rows(Status(name="Pending", sort_order=5),
                         ignore_check_rules=True)

        result = self.run_command()

        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("Unexpected status 'Pending'", result.output)
        self.assertEqual(self.statuses_in_db(), {"Pending": 5})


class SeedStatusesDatabaseErrorTest(unittest.TestCase):
    """A database that was never migrated: the statuses table does not exist."""

    def setUp(self):
        self.app = create_app(SeedTestConfig)
        self.context = self.app.app_context()
        self.context.push()
        # Deliberately NO table is created here.
        self.runner = self.app.test_cli_runner()

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.context.pop()

    def test_database_error_is_reported_and_rolled_back(self):
        result = self.runner.invoke(args=["seed-statuses"])

        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("Database error", result.output)
        self.assertIn("No changes were saved", result.output)
        # The session was rolled back and can still be used afterwards.
        self.assertEqual(db.session.scalar(text("SELECT 1")), 1)


if __name__ == "__main__":
    unittest.main()
