"""
tests/test_student_api.py

Purpose: Automated tests for the Student API in app/routes/student.py:
    GET  /api/student/me
    GET  /api/student/complaints
    GET  /api/student/complaints/<id>
    GET  /api/student/complaint-options
    POST /api/student/complaints

Run from the project root, inside the activated virtual environment:
    python -m pytest

These tests do NOT touch the real PostgreSQL database. Each test builds the
7 tables in a new in-memory SQLite database (tests/sqlite_test_database.py)
that disappears when the test ends.

HOW A LOGGED-IN STUDENT IS SIMULATED (test-only)
------------------------------------------------
Tests never use real Firebase credentials, so the real login hook
get_verified_firebase_uid() refuses every token (401). To test the endpoints,
login_as() temporarily replaces that ONE function with unittest.mock.patch,
inside the test only. The patch is undone automatically after each test.
Nothing in the application, its settings or .env can switch this on.
The real token check itself is tested with a mocked Firebase SDK in
tests/test_firebase_auth.py.
"""

import re
import unittest
from datetime import datetime
from unittest import mock

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.extensions import db
from app.models import (
    Assignment,
    Category,
    Complaint,
    ComplaintUpdate,
    Department,
    Status,
    User,
)
from app.routes import student as student_routes
from app.seed import seed_initial_data, seed_statuses
from config import Config
from sqlite_test_database import build_test_database

UTC_ISO_FORMAT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

VALID_BODY = {
    "title": "Projector not working in Lab 3",
    "description": "The projector in Lab 3 does not turn on since Monday morning.",
}


class ApiTestConfig(Config):
    """Settings for these tests only (independent of the real .env file)."""

    TESTING = True
    SECRET_KEY = "test-secret-key"
    # "sqlite://" = a temporary database in memory, never the real one.
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    # The PostgreSQL-only options in Config (connect_timeout) do not apply.
    SQLALCHEMY_ENGINE_OPTIONS = {}
    # Never load real Firebase credentials in tests.
    FIREBASE_CREDENTIALS_PATH = None


class StudentApiTestCase(unittest.TestCase):
    """Shared set-up: tables, seeded lookup data and four users."""

    SEED_STATUSES = True

    def setUp(self):
        self.app = create_app(ApiTestConfig)
        self.context = self.app.app_context()
        self.context.push()
        build_test_database()
        if self.SEED_STATUSES:
            seed_statuses()
        seed_initial_data()

        self.cs = self.department("Computer Science")
        self.student_a = self.add_user("uid-student-a", "Ayesha Khan", "Student")
        self.student_b = self.add_user("uid-student-b", "Bilal Ahmed", "Student")
        self.staff = self.add_user("uid-staff", "Sara Malik", "Staff", self.cs)
        self.other_staff = self.add_user("uid-staff-2", "Usman Tariq", "Staff", self.cs)
        self.admin = self.add_user("uid-admin", "Admin User", "Admin")
        db.session.commit()

        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()  # the in-memory database is thrown away here
        self.context.pop()

    # ---------- Helpers ----------

    def login_as(self, firebase_uid):
        """TEST-ONLY: pretend Firebase verified this uid for this test."""
        patcher = mock.patch.object(
            student_routes, "get_verified_firebase_uid", return_value=firebase_uid
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def add_user(self, uid, name, role, department=None):
        user = User(
            firebase_uid=uid,
            full_name=name,
            email=uid + "@uni.test",
            role=role,
            department=department,
        )
        db.session.add(user)
        return user

    def department(self, name):
        return db.session.scalar(select(Department).where(Department.name == name))

    def category(self, department_name, category_name):
        return db.session.scalar(
            select(Category)
            .join(Department)
            .where(Department.name == department_name, Category.name == category_name)
        )

    def status(self, name):
        return db.session.scalar(select(Status).where(Status.name == name))

    def add_complaint(self, student, title="Wi-Fi keeps disconnecting",
                      category=None, status="Open", created_at=None):
        complaint = Complaint(
            title=title,
            description="The connection drops every few minutes in the library.",
            student=student,
            category=category or self.category("Computer Science", "Software or internet issue"),
            status=self.status(status),
            created_at=created_at or datetime(2026, 11, 20, 9, 0, 0),
            updated_at=created_at or datetime(2026, 11, 20, 9, 0, 0),
        )
        db.session.add(complaint)
        db.session.commit()
        return complaint

    def count(self, model):
        db.session.expire_all()
        return db.session.scalar(select(func.count()).select_from(model))

    def post_complaint(self, body):
        return self.client.post("/api/student/complaints", json=body)

    def valid_body(self, **changes):
        body = dict(VALID_BODY)
        body["category_id"] = self.category("Computer Science", "Lab equipment issue").id
        body.update(changes)
        return body


# ===========================================================================
# Authentication and authorisation
# ===========================================================================
class AuthenticationTest(StudentApiTestCase):

    ENDPOINTS = (
        ("GET", "/api/student/complaints"),
        ("GET", "/api/student/complaints/1"),
        ("GET", "/api/student/complaint-options"),
        ("POST", "/api/student/complaints"),
    )

    def call(self, method, url, **kwargs):
        if method == "POST":
            kwargs.setdefault("json", VALID_BODY)
        return self.client.open(url, method=method, **kwargs)

    def test_every_endpoint_returns_401_without_login(self):
        for method, url in self.ENDPOINTS:
            response = self.call(method, url)
            self.assertEqual(response.status_code, 401, url)
            self.assertEqual(response.get_json(), {"error": "Please log in to continue."})
            self.assertEqual(response.headers.get("WWW-Authenticate"), "Bearer")

    def test_identity_sent_by_the_browser_is_never_trusted(self):
        # A token-like header, an id header, an id in the URL and in the body:
        # none of them may log anyone in.
        for method, url in self.ENDPOINTS:
            response = self.call(
                method,
                url + "?student_id=%d" % self.student_a.id,
                headers={
                    "Authorization": "Bearer uid-student-a",
                    "X-Student-Id": str(self.student_a.id),
                    "X-Firebase-Uid": "uid-student-a",
                },
                json={**VALID_BODY, "student_id": self.student_a.id},
            )
            self.assertEqual(response.status_code, 401, url)
        self.assertEqual(self.count(Complaint), 0)

    def test_real_login_hook_refuses_tokens_when_firebase_is_not_configured(self):
        # Tests never load real Firebase credentials, so the real hook must
        # refuse every token (fail closed). Mocked Firebase tests are in
        # tests/test_firebase_auth.py.
        self.assertIsNone(self.app.extensions["firebase_admin"])
        with self.app.test_request_context(headers={"Authorization": "Bearer abc"}):
            self.assertIsNone(student_routes.get_verified_firebase_uid())

    def test_unregistered_firebase_user_gets_403(self):
        self.login_as("uid-nobody")
        response = self.client.get("/api/student/complaints")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.get_json(),
                         {"error": "Your account is not registered in CampusConnect."})

    def test_staff_and_admin_get_403(self):
        for uid in ("uid-staff", "uid-admin"):
            with self.subTest(uid=uid):
                patcher = mock.patch.object(
                    student_routes, "get_verified_firebase_uid", return_value=uid
                )
                with patcher:
                    for method, url in self.ENDPOINTS:
                        response = self.call(method, url)
                        self.assertEqual(response.status_code, 403, url)
                        self.assertEqual(response.get_json(),
                                         {"error": "Only students can use this page."})
        self.assertEqual(self.count(Complaint), 0)


# ===========================================================================
# GET /api/student/complaints and /api/student/complaints/<id>
# ===========================================================================
class ReadComplaintsTest(StudentApiTestCase):

    def test_empty_list(self):
        self.login_as("uid-student-a")
        response = self.client.get("/api/student/complaints")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"complaints": []})

    def test_list_contains_only_my_complaints_newest_first(self):
        older = self.add_complaint(self.student_a, "My older complaint",
                                   created_at=datetime(2026, 11, 1, 8, 0, 0))
        newer = self.add_complaint(self.student_a, "My newer complaint",
                                   created_at=datetime(2026, 11, 5, 8, 0, 0))
        self.add_complaint(self.student_b, "Bilal's private complaint")

        self.login_as("uid-student-a")
        complaints = self.client.get("/api/student/complaints").get_json()["complaints"]

        self.assertEqual([c["id"] for c in complaints], [newer.id, older.id])
        self.assertNotIn("Bilal", str(complaints))

    def test_other_students_complaint_is_404_like_a_missing_one(self):
        theirs = self.add_complaint(self.student_b)
        self.login_as("uid-student-a")

        not_mine = self.client.get("/api/student/complaints/%d" % theirs.id)
        missing = self.client.get("/api/student/complaints/999999")

        self.assertEqual(not_mine.status_code, 404)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(not_mine.get_json(), missing.get_json())
        self.assertEqual(not_mine.get_json(), {"error": "Complaint not found."})

    def test_complaint_json_fields_and_formats(self):
        category = self.category("Hostel Management", "Other")
        complaint = self.add_complaint(self.student_a, "Broken window in room 12",
                                       category=category, status="In Progress",
                                       created_at=datetime(2026, 11, 26, 8, 15, 0))
        open_status, in_progress = self.status("Open"), self.status("In Progress")
        # Assignment history: Usman first, then Sara (the current one).
        db.session.add_all([
            Assignment(complaint=complaint, staff=self.other_staff,
                       assigned_by=self.admin,
                       assigned_at=datetime(2026, 11, 26, 9, 0, 0),
                       unassigned_at=datetime(2026, 11, 26, 10, 0, 0)),
            Assignment(complaint=complaint, staff=self.staff,
                       assigned_at=datetime(2026, 11, 26, 10, 0, 0)),
            ComplaintUpdate(complaint=complaint, author=self.student_a,
                            note="Complaint submitted.", new_status=open_status,
                            created_at=datetime(2026, 11, 26, 8, 15, 0)),
            ComplaintUpdate(complaint=complaint, author=self.staff,
                            note="A technician will visit tomorrow.",
                            old_status=open_status,
                            new_status=in_progress,
                            created_at=datetime(2026, 11, 26, 10, 30, 0)),
        ])
        db.session.commit()

        self.login_as("uid-student-a")
        response = self.client.get("/api/student/complaints/%d" % complaint.id)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()["complaint"]

        self.assertEqual(set(data), {
            "id", "title", "description", "category_id", "category", "department",
            "status", "assigned_to", "created_at", "updated_at", "updates",
        })
        self.assertEqual(data["category_id"], category.id)
        self.assertEqual(data["category"], "Other")
        self.assertEqual(data["department"], "Hostel Management")  # from the category
        self.assertEqual(data["status"], "In Progress")
        self.assertEqual(data["assigned_to"], "Sara Malik")  # current assignment only
        self.assertEqual(data["created_at"], "2026-11-26T08:15:00Z")
        self.assertRegex(data["updated_at"], UTC_ISO_FORMAT)

        self.assertEqual(data["updates"], [
            {"id": data["updates"][0]["id"], "created_at": "2026-11-26T08:15:00Z",
             "author_name": "Ayesha Khan", "author_role": "Student",
             "note": "Complaint submitted.", "old_status": None, "new_status": "Open"},
            {"id": data["updates"][1]["id"], "created_at": "2026-11-26T10:30:00Z",
             "author_name": "Sara Malik", "author_role": "Staff",
             "note": "A technician will visit tomorrow.",
             "old_status": "Open", "new_status": "In Progress"},
        ])

        # The list endpoint returns the same object (the dashboard needs updates).
        listed = self.client.get("/api/student/complaints").get_json()["complaints"]
        self.assertEqual(listed, [data])

    def test_no_private_data_is_sent(self):
        complaint = self.add_complaint(self.student_a)
        db.session.add(Assignment(complaint=complaint, staff=self.staff))
        db.session.commit()
        self.login_as("uid-student-a")

        text = self.client.get("/api/student/complaints").get_data(as_text=True)

        for private in ("@uni.test", "uid-", "firebase", "student_id", "email"):
            self.assertNotIn(private, text)

    def test_unassigned_complaint_has_null_assigned_to(self):
        self.add_complaint(self.student_a)
        self.login_as("uid-student-a")
        complaint = self.client.get("/api/student/complaints").get_json()["complaints"][0]
        self.assertIsNone(complaint["assigned_to"])


# ===========================================================================
# GET /api/student/complaint-options
# ===========================================================================
class ComplaintOptionsTest(StudentApiTestCase):

    def test_categories_have_department_names_and_statuses_are_ordered(self):
        self.login_as("uid-student-a")
        response = self.client.get("/api/student/complaint-options")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()

        self.assertEqual(set(data), {"categories", "statuses"})
        self.assertEqual(data["statuses"], ["Open", "In Progress", "Resolved", "Closed"])
        self.assertEqual(len(data["categories"]), 21)
        for item in data["categories"]:
            self.assertEqual(set(item), {"id", "name", "department_id", "department"})

        others = [c for c in data["categories"] if c["name"] == "Other"]
        self.assertEqual(len(others), 5)
        self.assertEqual(len({c["id"] for c in others}), 5)
        self.assertEqual(len({c["department"] for c in others}), 5)

    def test_categories_are_grouped_by_department_with_other_last(self):
        self.login_as("uid-student-a")
        categories = self.client.get("/api/student/complaint-options").get_json()["categories"]

        departments = [c["department"] for c in categories]
        self.assertEqual(departments, sorted(departments))
        hostel = [c["name"] for c in categories if c["department"] == "Hostel Management"]
        self.assertEqual(hostel, ["Electricity or water", "Hostel facilities",
                                  "Room maintenance", "Other"])


# ===========================================================================
# POST /api/student/complaints
# ===========================================================================
class CreateComplaintTest(StudentApiTestCase):

    def setUp(self):
        super().setUp()
        self.login_as("uid-student-a")

    def test_valid_complaint_is_created_with_initial_update(self):
        category = self.category("Examination Office", "Other")
        response = self.post_complaint(self.valid_body(category_id=category.id))

        self.assertEqual(response.status_code, 201)
        data = response.get_json()["complaint"]
        self.assertEqual(data["title"], VALID_BODY["title"])
        self.assertEqual(data["category_id"], category.id)
        self.assertEqual(data["category"], "Other")
        self.assertEqual(data["department"], "Examination Office")
        self.assertEqual(data["status"], "Open")
        self.assertIsNone(data["assigned_to"])
        self.assertRegex(data["created_at"], UTC_ISO_FORMAT)
        self.assertRegex(data["updated_at"], UTC_ISO_FORMAT)
        self.assertEqual(len(data["updates"]), 1)
        self.assertEqual(data["updates"][0]["note"], "Complaint submitted.")
        self.assertEqual(data["updates"][0]["author_name"], "Ayesha Khan")

        # Check the rows in the database.
        complaint = db.session.get(Complaint, data["id"])
        self.assertEqual(complaint.student_id, self.student_a.id)
        self.assertEqual(complaint.status.name, "Open")
        self.assertEqual(complaint.category_id, category.id)
        [update] = complaint.updates
        self.assertEqual(update.note, "Complaint submitted.")
        self.assertIsNone(update.old_status_id)
        self.assertEqual(update.new_status_id, self.status("Open").id)
        self.assertEqual(update.author_id, self.student_a.id)

        # It now appears in the student's list.
        listed = self.client.get("/api/student/complaints").get_json()["complaints"]
        self.assertEqual([c["id"] for c in listed], [data["id"]])

    def test_owner_status_and_department_cannot_be_chosen_by_the_browser(self):
        response = self.post_complaint(self.valid_body(
            student_id=self.student_b.id,
            student=self.student_b.id,
            status="Closed",
            status_id=self.status("Closed").id,
            department_id=self.department("Hostel Management").id,
        ))

        self.assertEqual(response.status_code, 201)
        complaint = db.session.get(Complaint, response.get_json()["complaint"]["id"])
        self.assertEqual(complaint.student_id, self.student_a.id)
        self.assertEqual(complaint.status.name, "Open")
        self.assertEqual(complaint.category.department.name, "Computer Science")

    def test_text_is_cleaned_before_saving(self):
        response = self.post_complaint(self.valid_body(
            title="   Broken \t window    lock  ",
            description="\r\n  The window lock is broken.\r\nIt cannot be closed.  \n",
        ))
        self.assertEqual(response.status_code, 201)
        complaint = db.session.get(Complaint, response.get_json()["complaint"]["id"])
        self.assertEqual(complaint.title, "Broken window lock")
        self.assertEqual(complaint.description,
                         "The window lock is broken.\nIt cannot be closed.")

    def test_category_id_may_be_sent_as_text(self):
        category_id = self.valid_body()["category_id"]
        response = self.post_complaint(self.valid_body(category_id=str(category_id)))
        self.assertEqual(response.status_code, 201)

    def test_validation_errors(self):
        long_title = "A" * 101
        long_description = "Detail " * 150  # over 1000 characters
        cases = [
            ({"title": ""}, "title", "Please enter a title for your complaint."),
            ({"title": None}, "title", "Please enter a title for your complaint."),
            ({"title": 12345}, "title", "Please enter a title for your complaint."),
            ({"title": "Wifi"}, "title", "The title must be at least 5 characters."),
            ({"title": long_title}, "title", "The title must be 100 characters or fewer."),
            ({"title": "12345 !!!"}, "title",
             "The title must contain words, not only numbers or symbols."),
            ({"category_id": None}, "category_id", "Please choose a category."),
            ({"category_id": ""}, "category_id", "Please choose a category."),
            ({"category_id": "abc"}, "category_id",
             "Please choose a valid category from the list."),
            ({"category_id": 0}, "category_id",
             "Please choose a valid category from the list."),
            ({"category_id": -3}, "category_id",
             "Please choose a valid category from the list."),
            ({"category_id": 2.5}, "category_id",
             "Please choose a valid category from the list."),
            ({"category_id": True}, "category_id",
             "Please choose a valid category from the list."),
            ({"category_id": 999999}, "category_id",
             "Please choose a valid category from the list."),
            ({"description": "   "}, "description", "Please describe the problem."),
            ({"description": "Too short."}, "description",
             "Please give more detail (at least 20 characters)."),
            ({"description": long_description}, "description",
             "The description must be 1000 characters or fewer."),
            ({"description": "1234567890 !!!!! 1234567890"}, "description",
             "The description must contain words, not only numbers or symbols."),
        ]
        for changes, field, message in cases:
            with self.subTest(changes=str(changes)[:60]):
                response = self.post_complaint(self.valid_body(**changes))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.get_json(), {"errors": {field: message}})
        self.assertEqual(self.count(Complaint), 0)
        self.assertEqual(self.count(ComplaintUpdate), 0)

    def test_all_problems_are_reported_together(self):
        response = self.post_complaint({})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.get_json()["errors"]),
                         {"title", "category_id", "description"})

    def test_body_must_be_a_json_object(self):
        for kwargs in ({"data": "not json", "content_type": "text/plain"},
                       {"data": "{broken", "content_type": "application/json"},
                       {"json": ["a", "list"]}):
            with self.subTest(kwargs=kwargs):
                response = self.client.post("/api/student/complaints", **kwargs)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.get_json(),
                                 {"error": "The request body must be a JSON object."})
        self.assertEqual(self.count(Complaint), 0)


# ===========================================================================
# Transactions: all or nothing
# ===========================================================================
class TransactionTest(StudentApiTestCase):

    def setUp(self):
        super().setUp()
        self.login_as("uid-student-a")

    def test_failed_initial_update_rolls_back_the_complaint(self):
        # A blank note breaks the ck_complaint_updates_note_not_blank rule,
        # so the database rejects the SECOND insert of the transaction.
        with mock.patch.object(student_routes, "INITIAL_UPDATE_NOTE", "   "):
            response = self.post_complaint(self.valid_body())

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.get_json(),
                         {"error": "Sorry, something went wrong. Please try again later."})
        # The complaint (first insert) was rolled back too.
        self.assertEqual(self.count(Complaint), 0)
        self.assertEqual(self.count(ComplaintUpdate), 0)
        # No database details reach the browser.
        text = response.get_data(as_text=True)
        for detail in ("CHECK", "constraint", "complaint_updates", "INSERT"):
            self.assertNotIn(detail, text)

    def test_api_still_works_after_a_rolled_back_request(self):
        with mock.patch.object(student_routes, "INITIAL_UPDATE_NOTE", "   "):
            self.post_complaint(self.valid_body())

        response = self.post_complaint(self.valid_body())

        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.count(Complaint), 1)
        self.assertEqual(self.count(ComplaintUpdate), 1)


class MissingOpenStatusTest(StudentApiTestCase):
    """A database where seed-statuses was never run."""

    SEED_STATUSES = False

    def test_create_fails_safely_without_open_status(self):
        self.login_as("uid-student-a")
        response = self.post_complaint(self.valid_body())

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.get_json(),
                         {"error": "Sorry, complaints cannot be submitted right now."})
        self.assertEqual(self.count(Complaint), 0)
        self.assertEqual(self.count(ComplaintUpdate), 0)


# ===========================================================================
# Who is logged in, unusual numbers and text, and changes students may not make
# ===========================================================================
class CurrentStudentTest(StudentApiTestCase):

    def test_me_returns_only_the_students_own_name_and_email(self):
        self.login_as("uid-student-a")
        response = self.client.get("/api/student/me")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {
            "student": {"full_name": "Ayesha Khan", "email": "uid-student-a@uni.test"}})

    def test_me_needs_a_student_login(self):
        self.assertEqual(self.client.get("/api/student/me").status_code, 401)
        for uid in ("uid-staff", "uid-admin", "uid-nobody"):
            with self.subTest(uid=uid):
                self.login_as(uid)
                self.assertEqual(self.client.get("/api/student/me").status_code, 403)

    def test_answers_are_not_kept_by_the_browser(self):
        self.assertEqual(self.client.get("/api/student/me").headers["Cache-Control"], "no-store")
        self.login_as("uid-student-a")
        self.assertEqual(
            self.client.get("/api/student/complaints").headers["Cache-Control"], "no-store")


class EdgeCaseTest(StudentApiTestCase):

    def setUp(self):
        super().setUp()
        self.login_as("uid-student-a")

    def test_numbers_too_big_for_postgresql_are_handled(self):
        for number in (2_147_483_648, 10**30):
            with self.subTest(number=number):
                response = self.client.get(f"/api/student/complaints/{number}")
                self.assertEqual(response.status_code, 404)
                body = dict(VALID_BODY, category_id=number)
                response = self.client.post("/api/student/complaints", json=body)
                self.assertEqual(response.status_code, 400)
                self.assertIn("category_id", response.get_json()["errors"])

    def test_strange_category_values_are_rejected_not_a_server_error(self):
        for value in ("\u00b2", "\u0663", "9" * 5000, True, 5.5, [1], {"id": 1}, -1, 0):
            with self.subTest(value=str(value)[:20]):
                response = self.client.post(
                    "/api/student/complaints", json=dict(VALID_BODY, category_id=value))
                self.assertEqual(response.status_code, 400)
                self.assertIn("category_id", response.get_json()["errors"])

    def test_nul_characters_are_removed(self):
        category = self.category("Computer Science", "Other")
        response = self.client.post("/api/student/complaints", json={
            "title": "Broken\x00 projector", "category_id": category.id,
            "description": "The projector\x00 in Lab 3 does not turn on."})
        self.assertEqual(response.status_code, 201)
        complaint = response.get_json()["complaint"]
        self.assertEqual(complaint["title"], "Broken projector")
        self.assertNotIn("\x00", complaint["description"])

    def test_students_cannot_change_or_delete_complaints(self):
        complaint = self.add_complaint(self.student_a)
        db.session.commit()
        url = f"/api/student/complaints/{complaint.id}"
        for method in ("put", "patch", "delete", "post"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(url, json={"status": "Closed"})
                self.assertEqual(response.status_code, 405)
        self.assertEqual(
            self.client.get(url).get_json()["complaint"]["status"], "Open")


class DatabaseRulesTest(StudentApiTestCase):
    """The database itself also refuses wrong data."""

    def assert_refused(self, *rows):
        db.session.add_all(rows)
        with self.assertRaises(IntegrityError):
            db.session.commit()
        db.session.rollback()

    def new_user(self, **changes):
        values = dict(firebase_uid="uid-new", full_name="New User",
                      email="new@uni.test", role="Student")
        return User(**{**values, **changes})

    def test_duplicate_uid_and_email_are_refused(self):
        self.assert_refused(self.new_user(firebase_uid="uid-student-a"))
        self.assert_refused(self.new_user(email="UID-Student-A@uni.test"))

    def test_role_and_department_rules(self):
        self.assert_refused(self.new_user(role="Superuser"))
        self.assert_refused(self.new_user(role="Staff"))  # Staff need a department
        self.assert_refused(self.new_user(role="Student", department_id=self.cs.id))

    def test_complaint_must_point_to_existing_rows(self):
        good = dict(title="Broken projector", description="The projector does not turn on.",
                    student_id=self.student_a.id, status_id=self.status("Open").id,
                    category_id=self.category("Computer Science", "Other").id)
        for column in ("student_id", "status_id", "category_id"):
            with self.subTest(column=column):
                self.assert_refused(Complaint(**{**good, column: 999999}))


if __name__ == "__main__":
    unittest.main()
