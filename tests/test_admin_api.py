"""
tests/test_admin_api.py

Purpose: Automated tests for the Admin API (app/routes/admin.py): who may use
it, and GET /api/admin/me. Complaints are tested in test_admin_complaints.py,
staff in test_admin_staff.py, users in the files test_admin_user*.py,
departments in test_admin_departments.py and the report in
test_admin_reports.py.

Run from the project root, inside the activated virtual environment:
    python -m pytest

Like the other API tests, these use an in-memory SQLite database and never
the real PostgreSQL database or real Firebase. The test users and the
explanation of the simulated login are in tests/test_student_api.py.
"""

from unittest import mock

from sqlalchemy.exc import OperationalError

from app import firebase_auth
from app.extensions import db
from app.models import User
from app.routes import admin as admin_routes
from app.routes import admin_users as admin_users_routes
from app.routes import staff as staff_routes
from app.routes import student as student_routes
from app.routes import users as users_routes
from test_student_api import StudentApiTestCase

ADMIN_ONLY = {"error": "Only administrators can use this page."}


class AdminApiTestCase(StudentApiTestCase):
    """self.inactive: the uids that Firebase would report as disabled or
    deleted. None = Firebase cannot be asked."""

    def setUp(self):
        super().setUp()
        self.inactive = set()
        for module in (admin_routes, admin_users_routes):
            patcher = mock.patch.object(
                module, "inactive_firebase_uids",
                side_effect=lambda uids: None if self.inactive is None
                else self.inactive & set(uids),
            )
            patcher.start()
            self.addCleanup(patcher.stop)

    def login_as(self, firebase_uid):
        """TEST-ONLY: pretend Firebase verified this uid, for every API."""
        for module in (admin_routes, staff_routes, users_routes, student_routes):
            patcher = mock.patch.object(
                module, "get_verified_firebase_uid", return_value=firebase_uid
            )
            patcher.start()
            self.addCleanup(patcher.stop)


class AdminAuthorizationTest(AdminApiTestCase):

    def admin_requests(self):
        """Every (method, URL) of the Admin API, read from the app itself, so
        that new endpoints are always included in these tests."""
        requests = []
        for rule in self.app.url_map.iter_rules():
            if rule.rule.startswith("/api/admin"):
                url = rule.rule
                for argument in rule.arguments:
                    url = url.replace("<int:%s>" % argument, "1")
                requests += [(method, url) for method in rule.methods - {"HEAD", "OPTIONS"}]
        self.assertIn(("GET", "/api/admin/me"), requests)
        self.assertIn(("POST", "/api/admin/complaints/1/assignments"), requests)
        self.assertIn(("PATCH", "/api/admin/staff/1"), requests)
        self.assertIn(("GET", "/api/admin/users"), requests)
        self.assertIn(("POST", "/api/admin/users"), requests)
        self.assertIn(("PATCH", "/api/admin/users/1"), requests)
        self.assertIn(("PUT", "/api/admin/users/1/account"), requests)
        self.assertIn(("POST", "/api/admin/departments"), requests)
        self.assertIn(("PATCH", "/api/admin/departments/1"), requests)
        self.assertIn(("POST", "/api/admin/departments/1/categories"), requests)
        self.assertIn(("PATCH", "/api/admin/categories/1"), requests)
        self.assertIn(("GET", "/api/admin/reports"), requests)
        return requests

    def assert_every_request_is(self, status_code, body=None, **kwargs):
        for method, url in self.admin_requests():
            with self.subTest(method=method, url=url):
                response = self.client.open(url, method=method, **kwargs)
                self.assertEqual(response.status_code, status_code)
                if body:
                    self.assertEqual(response.get_json(), body)

    def test_logged_out_is_401(self):
        self.assert_every_request_is(401, {"error": "Please log in to continue."})
        response = self.client.get("/api/admin/me")
        self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")

    def test_student_is_403(self):
        self.login_as("uid-student-a")
        self.assert_every_request_is(403, ADMIN_ONLY)

    def test_staff_is_403(self):
        self.login_as("uid-staff")
        self.assert_every_request_is(403, ADMIN_ONLY)

    def test_unregistered_user_is_403_and_no_account_is_created(self):
        before = self.count(User)
        self.login_as("uid-nobody")
        self.assert_every_request_is(
            403, {"error": "Your account is not registered in CampusConnect."})
        self.assertEqual(self.count(User), before)

    def test_role_sent_by_the_browser_is_ignored(self):
        self.login_as("uid-student-a")
        self.assert_every_request_is(
            403, ADMIN_ONLY,
            query_string={"role": "Admin", "user_id": self.admin.id},
            headers={"X-Role": "Admin", "X-Firebase-Uid": "uid-admin"},
        )

    def test_whole_chain_from_token_to_database_role(self):
        """The real login check, with only the Firebase SDK mocked."""
        self.app.extensions["firebase_admin"] = object()
        headers = {"Authorization": "Bearer header.payload.signature"}
        with mock.patch.object(firebase_auth.auth, "verify_id_token") as verify:
            verify.return_value = {"uid": "uid-admin"}
            self.assertEqual(
                self.client.get("/api/admin/me", headers=headers).status_code, 200)
            # A role inside the token does not help: the database decides.
            verify.return_value = {"uid": "uid-staff", "role": "Admin", "admin": True}
            self.assertEqual(
                self.client.get("/api/admin/me", headers=headers).status_code, 403)
            for error in (firebase_auth.auth.ExpiredIdTokenError("expired", None),
                          firebase_auth.auth.InvalidIdTokenError("invalid")):
                verify.side_effect = error
                self.assertEqual(
                    self.client.get("/api/admin/me", headers=headers).status_code, 401)

    def test_access_ends_when_the_role_changes(self):
        self.login_as("uid-admin")
        self.assertEqual(self.client.get("/api/admin/me").status_code, 200)
        self.admin.role = "Student"
        db.session.commit()
        self.assertEqual(self.client.get("/api/admin/me").status_code, 403)

    def test_admin_cannot_use_the_student_or_staff_api(self):
        self.login_as("uid-admin")
        for url in ("/api/student/complaints", "/api/staff/complaints"):
            self.assertEqual(self.client.get(url).status_code, 403, url)


class AdminMeTest(AdminApiTestCase):

    def setUp(self):
        super().setUp()
        self.login_as("uid-admin")

    def test_me(self):
        response = self.client.get("/api/admin/me")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {
            "admin": {"full_name": "Admin User", "email": "uid-admin@uni.test"}})
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_database_errors_are_not_shown(self):
        error = OperationalError("SELECT secret", {}, Exception("password"))
        with mock.patch.object(db.session, "scalar", side_effect=error):
            response = self.client.get("/api/admin/me")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret", response.get_data(as_text=True))
