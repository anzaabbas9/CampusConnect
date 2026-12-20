"""
tests/test_firebase_auth.py

Purpose: Automated tests for Firebase login (app/firebase_auth.py) and its
connection to the Student API.

Run from the project root, inside the activated virtual environment:
    python -m pytest

NO REAL FIREBASE IS USED. The Firebase Admin SDK is replaced with mocks:
- firebase_admin.initialize_app / credentials.Certificate are mocked, and the
  "key file" is an empty temporary file with no real key in it;
- auth.verify_id_token is mocked to return a decoded token, or to raise the
  same errors the real SDK raises (expired, revoked, invalid, ...).
No network call is made and no real credentials are read.
"""

import os
import tempfile
import unittest
from unittest import mock

from firebase_admin import auth, exceptions
from google.auth.exceptions import TransportError
from sqlalchemy import func, select

from app import create_app
from app import firebase_auth
from app.extensions import db
from app.models import Complaint, User
from config import Config
from test_student_api import StudentApiTestCase

FAKE_TOKEN = "fake.header.payload-signature-for-tests"
FAKE_FIREBASE_APP = object()  # stands in for the initialised Firebase app


def firebase_error(name):
    """Build the error the real SDK raises, without any network call."""
    errors = {
        "expired": lambda: auth.ExpiredIdTokenError("Token expired.", cause=None),
        "revoked": lambda: auth.RevokedIdTokenError("Token revoked."),
        "invalid": lambda: auth.InvalidIdTokenError("Bad signature."),
        "disabled": lambda: auth.UserDisabledError("User disabled."),
        "malformed": lambda: ValueError("Illegal ID token provided."),
        "unexpected": lambda: RuntimeError("Something odd."),
    }
    return errors[name]()


# What the real SDK raises when Firebase cannot be reached.
CONNECTION_ERRORS = (
    auth.CertificateFetchError("Network down.", cause=None),
    TransportError("Network down."),
    exceptions.UnavailableError("Network down."),
    exceptions.DeadlineExceededError("No answer."),
    exceptions.InternalError("Firebase has a problem."),
)


class FirebaseTestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    FIREBASE_CREDENTIALS_PATH = None


# ===========================================================================
# 1. Starting the Firebase Admin SDK
# ===========================================================================
class InitFirebaseTest(unittest.TestCase):

    def setUp(self):
        self.app = create_app(FirebaseTestConfig)
        # An empty temporary file: init_firebase() only needs it to exist,
        # because credentials.Certificate is mocked.
        handle, self.key_path = tempfile.mkstemp(suffix=".json")
        os.close(handle)
        self.addCleanup(os.remove, self.key_path)

    def configure(self, path):
        self.app.config["FIREBASE_CREDENTIALS_PATH"] = path

    def test_app_starts_without_firebase_and_refuses_logins(self):
        self.assertIsNone(self.app.extensions["firebase_admin"])

    def test_empty_setting_is_reported_and_nothing_is_started(self):
        for value in (None, ""):
            self.configure(value)
            with mock.patch.object(firebase_auth.firebase_admin, "initialize_app") as start, \
                    self.assertLogs(self.app.logger, "WARNING") as logs:
                self.assertIsNone(firebase_auth.init_firebase(self.app))
            start.assert_not_called()
            self.assertIsNone(self.app.extensions["firebase_admin"])
            self.assertIn("FIREBASE_CREDENTIALS_PATH is empty", logs.output[0])

    def test_missing_key_file_is_reported_without_the_path(self):
        missing = os.path.join(tempfile.gettempdir(), "no-such-campusconnect-key.json")
        self.configure(missing)
        with mock.patch.object(firebase_auth.firebase_admin, "initialize_app") as start, \
                self.assertLogs(self.app.logger, "WARNING") as logs:
            self.assertIsNone(firebase_auth.init_firebase(self.app))
        start.assert_not_called()
        self.assertIn("does not point to an existing file", logs.output[0])
        self.assertNotIn("no-such-campusconnect-key", "\n".join(logs.output))

    def test_valid_key_file_starts_a_named_firebase_app(self):
        self.configure(self.key_path)
        with mock.patch.object(firebase_auth.firebase_admin, "get_app",
                               side_effect=ValueError("not started")), \
                mock.patch.object(firebase_auth.credentials, "Certificate") as certificate, \
                mock.patch.object(firebase_auth.firebase_admin, "initialize_app",
                                  return_value=FAKE_FIREBASE_APP) as start:
            result = firebase_auth.init_firebase(self.app)

        certificate.assert_called_once_with(self.key_path)
        start.assert_called_once_with(certificate.return_value, name="campusconnect")
        self.assertIs(result, FAKE_FIREBASE_APP)
        self.assertIs(self.app.extensions["firebase_admin"], FAKE_FIREBASE_APP)

    def test_already_started_firebase_app_is_reused(self):
        self.configure(self.key_path)
        with mock.patch.object(firebase_auth.firebase_admin, "get_app",
                               return_value=FAKE_FIREBASE_APP), \
                mock.patch.object(firebase_auth.firebase_admin, "initialize_app") as start:
            self.assertIs(firebase_auth.init_firebase(self.app), FAKE_FIREBASE_APP)
        start.assert_not_called()

    def test_relative_path_is_read_from_the_project_root(self):
        project_root = os.path.dirname(self.app.root_path)
        handle, absolute = tempfile.mkstemp(suffix=".json", dir=project_root)
        os.close(handle)
        self.addCleanup(os.remove, absolute)
        self.configure(os.path.basename(absolute))
        with mock.patch.object(firebase_auth.firebase_admin, "get_app",
                               side_effect=ValueError("not started")), \
                mock.patch.object(firebase_auth.credentials, "Certificate") as certificate, \
                mock.patch.object(firebase_auth.firebase_admin, "initialize_app",
                                  return_value=FAKE_FIREBASE_APP):
            firebase_auth.init_firebase(self.app)
        certificate.assert_called_once_with(absolute)

    def test_broken_key_file_fails_closed_without_logging_its_contents(self):
        self.configure(self.key_path)
        secret_text = "-----BEGIN PRIVATE KEY----- abc123"
        with mock.patch.object(firebase_auth.firebase_admin, "get_app",
                               side_effect=ValueError("not started")), \
                mock.patch.object(firebase_auth.credentials, "Certificate",
                                  side_effect=ValueError(secret_text)), \
                self.assertLogs(self.app.logger, "ERROR") as logs:
            self.assertIsNone(firebase_auth.init_firebase(self.app))

        self.assertIsNone(self.app.extensions["firebase_admin"])
        output = "\n".join(logs.output)
        self.assertIn("ValueError", output)
        self.assertNotIn("PRIVATE KEY", output)
        self.assertNotIn("abc123", output)


# ===========================================================================
# 2. verify_bearer_token()
# ===========================================================================
class VerifyBearerTokenTest(unittest.TestCase):

    def setUp(self):
        self.app = create_app(FirebaseTestConfig)
        self.app.extensions["firebase_admin"] = FAKE_FIREBASE_APP  # "configured"
        self.context = self.app.app_context()
        self.context.push()
        self.addCleanup(self.context.pop)
        patcher = mock.patch.object(firebase_auth.auth, "verify_id_token")
        self.verify_id_token = patcher.start()
        self.addCleanup(patcher.stop)

    def test_valid_token_returns_the_verified_uid(self):
        self.verify_id_token.return_value = {"uid": "uid-student-a", "email": "a@uni.test"}

        uid = firebase_auth.verify_bearer_token("Bearer " + FAKE_TOKEN)

        self.assertEqual(uid, "uid-student-a")
        # Checked against OUR Firebase app, and revoked tokens are refused.
        self.verify_id_token.assert_called_once_with(
            FAKE_TOKEN, app=FAKE_FIREBASE_APP, check_revoked=True,
            clock_skew_seconds=firebase_auth.CLOCK_SKEW_SECONDS,
        )

    def test_scheme_is_case_insensitive(self):
        self.verify_id_token.return_value = {"uid": "uid-student-a"}
        self.assertEqual(firebase_auth.verify_bearer_token("bearer " + FAKE_TOKEN),
                         "uid-student-a")

    def test_missing_or_malformed_header_returns_none_without_calling_firebase(self):
        for header in (None, "", "   ", FAKE_TOKEN, "Basic dXNlcjpwYXNz",
                       "Bearer", "Bearer ", "Bearer  " + FAKE_TOKEN,
                       "Bearer a b", "Token " + FAKE_TOKEN,
                       "Bearer " + "x" * 8193, 12345, b"Bearer abc"):
            with self.subTest(header=str(header)[:40]):
                self.assertIsNone(firebase_auth.verify_bearer_token(header))
        self.verify_id_token.assert_not_called()

    def test_every_firebase_error_returns_none(self):
        for name in ("expired", "revoked", "invalid", "disabled",
                     "malformed", "unexpected"):
            with self.subTest(error=name):
                self.verify_id_token.side_effect = firebase_error(name)
                with self.assertLogs(self.app.logger, "INFO") as logs:
                    self.assertIsNone(
                        firebase_auth.verify_bearer_token("Bearer " + FAKE_TOKEN)
                    )
                # The token itself is never written to the log.
                self.assertNotIn(FAKE_TOKEN, "\n".join(logs.output))

    def test_no_connection_to_firebase_is_not_a_bad_login(self):
        for error in CONNECTION_ERRORS:
            with self.subTest(error=type(error).__name__):
                self.verify_id_token.side_effect = error
                with self.assertLogs(self.app.logger, "ERROR") as logs, \
                        self.assertRaises(firebase_auth.FirebaseUnavailable):
                    firebase_auth.verify_bearer_token("Bearer " + FAKE_TOKEN)
                self.assertIn("cannot be reached", logs.output[0])
                self.assertNotIn(FAKE_TOKEN, logs.output[0])

    def test_expired_token_is_logged_as_expired(self):
        self.verify_id_token.side_effect = firebase_error("expired")
        with self.assertLogs(self.app.logger, "INFO") as logs:
            firebase_auth.verify_bearer_token("Bearer " + FAKE_TOKEN)
        self.assertIn("expired", logs.output[0])

    def test_token_without_a_usable_uid_returns_none(self):
        for decoded in ({}, {"uid": ""}, {"uid": None}, {"uid": 42},
                        {"uid": "u" * 129}, None, "not a dict"):
            with self.subTest(decoded=str(decoded)[:30]):
                self.verify_id_token.return_value = decoded
                self.assertIsNone(firebase_auth.verify_bearer_token("Bearer " + FAKE_TOKEN))

    def test_firebase_not_configured_returns_none_without_calling_firebase(self):
        self.app.extensions["firebase_admin"] = None
        self.verify_id_token.return_value = {"uid": "uid-student-a"}

        self.assertIsNone(firebase_auth.verify_bearer_token("Bearer " + FAKE_TOKEN))
        self.verify_id_token.assert_not_called()


# ===========================================================================
# inactive_firebase_uids()
# ===========================================================================
class InactiveFirebaseUidsTest(unittest.TestCase):

    def setUp(self):
        self.app = create_app(FirebaseTestConfig)
        self.app.extensions["firebase_admin"] = FAKE_FIREBASE_APP  # "configured"
        self.context = self.app.app_context()
        self.context.push()
        self.addCleanup(self.context.pop)
        patcher = mock.patch.object(firebase_auth.auth, "get_users")
        self.get_users = patcher.start()
        self.addCleanup(patcher.stop)

    def firebase_has(self, accounts):
        """accounts: {uid: disabled}. Other uids do not exist in Firebase."""
        def get_users(identifiers, app):
            self.assertIs(app, FAKE_FIREBASE_APP)
            self.assertLessEqual(len(identifiers), 100)
            return mock.Mock(users=[
                mock.Mock(uid=i.uid, disabled=accounts[i.uid])
                for i in identifiers if i.uid in accounts
            ])
        self.get_users.side_effect = get_users

    def test_disabled_and_deleted_accounts(self):
        self.firebase_has({"uid-active": False, "uid-disabled": True})
        self.assertEqual(
            firebase_auth.inactive_firebase_uids(["uid-active", "uid-disabled", "uid-deleted"]),
            {"uid-disabled", "uid-deleted"})

    def test_more_than_100_accounts(self):
        uids = [f"uid-{number}" for number in range(250)]
        self.firebase_has(dict.fromkeys(uids[1:], False))
        self.assertEqual(firebase_auth.inactive_firebase_uids(uids), {"uid-0"})
        self.assertEqual(self.get_users.call_count, 3)

    def test_nobody_to_check(self):
        self.assertEqual(firebase_auth.inactive_firebase_uids([]), set())
        self.get_users.assert_not_called()

    def test_none_when_firebase_cannot_be_asked(self):
        self.get_users.side_effect = RuntimeError("secret detail")
        with self.assertLogs(self.app.logger, "ERROR") as logs:
            self.assertIsNone(firebase_auth.inactive_firebase_uids(["uid-active"]))
        self.assertNotIn("secret detail", "\n".join(logs.output))
        self.app.extensions["firebase_admin"] = None
        self.assertIsNone(firebase_auth.inactive_firebase_uids(["uid-active"]))


# ===========================================================================
# 3. The whole chain: token -> verified uid -> users row -> database role
# ===========================================================================
class StudentApiWithFirebaseTest(StudentApiTestCase):
    """Uses the REAL login hook of the Student API, with only the Firebase SDK
    mocked. Users: student A, student B, two Staff and one Admin (see
    StudentApiTestCase)."""

    def setUp(self):
        super().setUp()
        self.app.extensions["firebase_admin"] = FAKE_FIREBASE_APP
        patcher = mock.patch.object(firebase_auth.auth, "verify_id_token")
        self.verify_id_token = patcher.start()
        self.addCleanup(patcher.stop)

    def token_for(self, uid, **claims):
        """Make the mocked Firebase accept FAKE_TOKEN as a login of uid."""
        self.verify_id_token.side_effect = None
        self.verify_id_token.return_value = {"uid": uid, **claims}
        return {"Authorization": "Bearer " + FAKE_TOKEN}

    def get_list(self, headers=None):
        return self.client.get("/api/student/complaints", headers=headers or {})

    # ---------- 401: not logged in ----------

    def test_missing_token_is_401(self):
        response = self.get_list()
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers.get("WWW-Authenticate"), "Bearer")
        self.verify_id_token.assert_not_called()

    def test_invalid_expired_and_revoked_tokens_are_401(self):
        for name in ("invalid", "expired", "revoked", "disabled", "malformed"):
            with self.subTest(error=name):
                self.verify_id_token.side_effect = firebase_error(name)
                response = self.get_list({"Authorization": "Bearer " + FAKE_TOKEN})
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.get_json(),
                                 {"error": "Please log in to continue."})

    def test_firebase_not_configured_is_401_even_for_a_good_token(self):
        self.app.extensions["firebase_admin"] = None
        response = self.get_list(self.token_for("uid-student-a"))
        self.assertEqual(response.status_code, 401)
        self.verify_id_token.assert_not_called()

    # ---------- 503: Firebase cannot be reached ----------

    def test_no_connection_to_firebase_is_503_in_every_api(self):
        """Nobody is let in, but the message does not blame the login."""
        headers = self.token_for("uid-student-a")
        complaints_before = db.session.scalar(select(func.count()).select_from(Complaint))
        requests = (("GET", "/api/me"), ("GET", "/api/student/complaints"),
                    ("POST", "/api/student/complaints"), ("GET", "/api/staff/complaints"),
                    ("POST", "/api/staff/complaints/1/updates"), ("GET", "/api/admin/users"),
                    ("POST", "/api/admin/complaints/1/assignments"),
                    ("PATCH", "/api/admin/staff/1"), ("PATCH", "/api/admin/users/1"),
                    ("PUT", "/api/admin/users/1/account"), ("POST", "/api/admin/users"),
                    ("POST", "/api/admin/users/1/password-email"))
        for error in CONNECTION_ERRORS:
            self.verify_id_token.side_effect = error
            for method, path in requests:
                with self.subTest(error=type(error).__name__, request=method + " " + path), \
                        self.assertLogs(self.app.logger, "ERROR"):
                    response = self.client.open(path, method=method, headers=headers, json={})
                    self.assertEqual(response.status_code, 503)
                    self.assertEqual(list(response.get_json()), ["error"])
                    self.assertIn("login service cannot be reached", response.get_json()["error"])
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                    self.assertNotIn("WWW-Authenticate", response.headers)
        self.assertEqual(db.session.scalar(select(func.count()).select_from(Complaint)),
                         complaints_before)

    # ---------- 200: a verified student ----------

    def test_valid_student_token_returns_only_that_students_complaints(self):
        self.add_complaint(self.student_a, "Ayesha's complaint")
        self.add_complaint(self.student_b, "Bilal's complaint")

        response = self.get_list(self.token_for("uid-student-a"))

        self.assertEqual(response.status_code, 200)
        titles = [c["title"] for c in response.get_json()["complaints"]]
        self.assertEqual(titles, ["Ayesha's complaint"])

    def test_new_complaint_belongs_to_the_token_owner(self):
        category = self.category("Computer Science", "Other")
        response = self.client.post(
            "/api/student/complaints",
            headers=self.token_for("uid-student-a"),
            json={"title": "Printer out of toner",
                  "description": "The printer in Lab 2 has had no toner for a week.",
                  "category_id": category.id,
                  "student_id": self.student_b.id},
        )
        self.assertEqual(response.status_code, 201)
        complaint = db.session.get(Complaint, response.get_json()["complaint"]["id"])
        self.assertEqual(complaint.student_id, self.student_a.id)

    # ---------- 403: verified, but not allowed ----------

    def test_unknown_firebase_uid_is_403_and_no_account_is_created(self):
        users_before = db.session.scalar(select(func.count()).select_from(User))

        response = self.get_list(self.token_for("uid-not-in-database",
                                                email="new@uni.test"))

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.get_json(),
                         {"error": "Your account is not registered in CampusConnect."})
        users_after = db.session.scalar(select(func.count()).select_from(User))
        self.assertEqual(users_after, users_before)

    def test_staff_and_admin_tokens_are_403(self):
        for uid in ("uid-staff", "uid-admin"):
            with self.subTest(uid=uid):
                response = self.get_list(self.token_for(uid))
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.get_json(),
                                 {"error": "Only students can use this page."})

    def test_role_comes_from_the_database_not_from_token_claims_or_headers(self):
        # A Staff account whose token carries made-up role claims, sent with
        # made-up role headers, is still Staff (403).
        headers = self.token_for("uid-staff", role="Student", admin=False,
                                 claims={"role": "Student"})
        headers.update({"X-Role": "Student", "X-User-Role": "Student",
                        "X-Firebase-Uid": "uid-student-a"})
        response = self.get_list(headers)
        self.assertEqual(response.status_code, 403)

        # A student whose token claims "Admin" is still only a student:
        # they see their own complaints and nothing more.
        self.add_complaint(self.student_b, "Bilal's complaint")
        response = self.get_list(self.token_for("uid-student-a", role="Admin", admin=True))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"complaints": []})

    def test_uid_in_headers_or_query_cannot_replace_a_verified_token(self):
        self.verify_id_token.side_effect = firebase_error("invalid")
        response = self.client.get(
            "/api/student/complaints?uid=uid-student-a&student_id=%d" % self.student_a.id,
            headers={"Authorization": "Bearer " + FAKE_TOKEN,
                     "X-Firebase-Uid": "uid-student-a",
                     "X-Student-Id": str(self.student_a.id)},
        )
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
