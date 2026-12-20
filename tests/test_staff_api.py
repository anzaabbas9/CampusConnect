"""
tests/test_staff_api.py

Purpose: Automated tests for the Staff API (app/routes/staff.py) and for
GET /api/me (app/routes/users.py), which tells the login page the role.

Run from the project root, inside the activated virtual environment:
    python -m pytest

Like the Student API tests, these use an in-memory SQLite database and never
the real PostgreSQL database or real Firebase. The test users, the test data
helpers and the explanation of the simulated login are in
tests/test_student_api.py.
"""

from datetime import datetime
from unittest import mock

from sqlalchemy.exc import OperationalError

from app import firebase_auth
from app.assign import assign_complaint
from app.extensions import db
from app.models import Complaint, ComplaintUpdate
from app.routes import staff as staff_routes
from app.routes import student as student_routes
from app.routes import users as users_routes
from test_student_api import UTC_ISO_FORMAT, StudentApiTestCase


class StaffApiTestCase(StudentApiTestCase):
    """self.mine is assigned to self.staff ("uid-staff", Sara Malik),
    self.theirs to self.other_staff, and self.unassigned to nobody."""

    def setUp(self):
        super().setUp()
        self.mine = self.add_complaint(self.student_a, "Wi-Fi keeps disconnecting")
        self.theirs = self.add_complaint(self.student_b, "Projector is broken")
        self.unassigned = self.add_complaint(self.student_b, "Printer out of toner")
        assign_complaint(self.mine.id, self.staff)
        assign_complaint(self.theirs.id, self.other_staff)

    def login_as(self, firebase_uid):
        """TEST-ONLY: pretend Firebase verified this uid, for every API."""
        for module in (staff_routes, users_routes, student_routes):
            patcher = mock.patch.object(
                module, "get_verified_firebase_uid", return_value=firebase_uid
            )
            patcher.start()
            self.addCleanup(patcher.stop)

    def url(self, complaint, updates=False):
        return f"/api/staff/complaints/{complaint.id}" + ("/updates" if updates else "")

    def post_update(self, complaint, note="", new_status=None, current_status="Open"):
        return self.client.post(self.url(complaint, updates=True), json={
            "note": note, "new_status": new_status, "current_status": current_status,
        })

    def set_status(self, complaint, name):
        complaint.status = self.status(name)
        db.session.commit()

    def assert_unchanged(self, complaint, status="Open"):
        db.session.expire_all()
        self.assertEqual(complaint.status.name, status)
        self.assertEqual(complaint.updates, [])


# ===========================================================================
# Who may use the Staff API
# ===========================================================================
class StaffAuthorizationTest(StaffApiTestCase):

    def call_all(self):
        """Call every Staff API endpoint for a complaint of self.staff."""
        yield self.client.get("/api/staff/me")
        yield self.client.get("/api/staff/complaints")
        yield self.client.get(self.url(self.mine))
        yield self.post_update(self.mine, "Hello")

    def test_not_logged_in_is_401(self):
        for response in self.call_all():
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        self.assert_unchanged(self.mine)

    def test_students_admins_and_unknown_users_are_403(self):
        for uid in ("uid-student-a", "uid-admin", "uid-nobody"):
            self.login_as(uid)
            for response in self.call_all():
                with self.subTest(uid=uid, url=response.request.path):
                    self.assertEqual(response.status_code, 403)
        self.assert_unchanged(self.mine)

    def test_role_and_identity_sent_by_the_browser_are_ignored(self):
        self.login_as("uid-student-a")
        response = self.client.get(
            f"/api/staff/complaints?role=Staff&staff_id={self.staff.id}",
            headers={"X-Role": "Staff", "X-Firebase-Uid": "uid-staff"},
        )
        self.assertEqual(response.status_code, 403)

    def test_whole_chain_from_token_to_database_role(self):
        """The real login check, with only the Firebase SDK mocked."""
        self.app.extensions["firebase_admin"] = object()
        headers = {"Authorization": "Bearer header.payload.signature"}
        with mock.patch.object(firebase_auth.auth, "verify_id_token") as verify:
            verify.return_value = {"uid": "uid-staff"}
            self.assertEqual(
                self.client.get("/api/staff/complaints", headers=headers).status_code, 200)
            # A role inside the token does not help: the database decides.
            verify.return_value = {"uid": "uid-student-a", "role": "Staff"}
            self.assertEqual(
                self.client.get("/api/staff/complaints", headers=headers).status_code, 403)

    def test_staff_still_cannot_use_the_student_api(self):
        self.login_as("uid-staff")
        self.assertEqual(self.client.get("/api/student/complaints").status_code, 403)


# ===========================================================================
# Reading complaints
# ===========================================================================
class StaffReadTest(StaffApiTestCase):

    def setUp(self):
        super().setUp()
        self.login_as("uid-staff")

    def test_me(self):
        response = self.client.get("/api/staff/me")
        self.assertEqual(response.get_json(), {"staff": {
            "full_name": "Sara Malik", "email": "uid-staff@uni.test",
            "department": "Computer Science",
        }})
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_list_contains_only_my_complaints(self):
        complaints = self.client.get("/api/staff/complaints").get_json()["complaints"]
        self.assertEqual([c["id"] for c in complaints], [self.mine.id])

    def test_list_is_newest_first(self):
        newer = self.add_complaint(self.student_a, created_at=datetime(2026, 12, 1, 9, 0))
        assign_complaint(newer.id, self.staff)
        complaints = self.client.get("/api/staff/complaints").get_json()["complaints"]
        self.assertEqual([c["id"] for c in complaints], [newer.id, self.mine.id])

    def test_details_have_exactly_the_agreed_fields(self):
        response = self.client.get(self.url(self.mine))
        complaint = response.get_json()["complaint"]
        self.assertEqual(set(complaint), {
            "id", "title", "description", "category_id", "category", "department",
            "status", "next_statuses", "student_name", "assigned_at", "created_at",
            "updated_at", "updates",
        })
        self.assertEqual(complaint["student_name"], "Ayesha Khan")
        self.assertEqual(complaint["next_statuses"], ["In Progress"])
        for field in ("assigned_at", "created_at", "updated_at"):
            self.assertRegex(complaint[field], UTC_ISO_FORMAT)
        # The student's e-mail and Firebase uid are never sent to staff.
        self.assertNotIn("uid-student-a", response.get_data(as_text=True))

    def test_other_complaints_look_like_missing_ones(self):
        expected = {"error": "Complaint not found."}
        for number in (self.theirs.id, self.unassigned.id, 999999, 99999999999999):
            with self.subTest(complaint=number):
                response = self.client.get(f"/api/staff/complaints/{number}")
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.get_json(), expected)

    def test_access_ends_after_reassignment(self):
        assign_complaint(self.mine.id, self.other_staff)
        self.assertEqual(
            self.client.get("/api/staff/complaints").get_json(), {"complaints": []})
        self.assertEqual(self.client.get(self.url(self.mine)).status_code, 404)
        self.assertEqual(self.post_update(self.mine, "Still me?").status_code, 404)
        self.assert_unchanged(self.mine)

    def test_database_errors_are_not_shown(self):
        error = OperationalError("SELECT secret", {}, Exception("password"))
        with mock.patch.object(staff_routes, "_my_complaints_query", side_effect=error):
            response = self.client.get("/api/staff/complaints")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret", response.get_data(as_text=True))


# ===========================================================================
# Adding notes and changing the status
# ===========================================================================
class StaffUpdateTest(StaffApiTestCase):

    def setUp(self):
        super().setUp()
        self.login_as("uid-staff")

    def test_note_only(self):
        before = datetime(2026, 11, 20, 9, 0)
        self.mine.updated_at = before
        db.session.commit()

        response = self.post_update(self.mine, "  Technician visits tomorrow.\r\nRoom 4.  ")

        self.assertEqual(response.status_code, 201)
        update = response.get_json()["complaint"]["updates"][-1]
        self.assertEqual(update["note"], "Technician visits tomorrow.\nRoom 4.")
        self.assertEqual((update["author_name"], update["author_role"]), ("Sara Malik", "Staff"))
        self.assertIsNone(update["new_status"])
        db.session.expire_all()
        self.assertEqual(self.mine.status.name, "Open")
        self.assertGreater(self.mine.updated_at, before)

    def test_status_change_is_saved_with_its_history(self):
        response = self.post_update(self.mine, new_status="In Progress")

        self.assertEqual(response.status_code, 201)
        complaint = response.get_json()["complaint"]
        self.assertEqual(complaint["status"], "In Progress")
        self.assertEqual(complaint["next_statuses"], ["Resolved"])
        db.session.expire_all()
        self.assertEqual(self.mine.status.name, "In Progress")
        update = self.mine.updates[-1]
        self.assertEqual((update.old_status.name, update.new_status.name, update.note),
                         ("Open", "In Progress", None))
        self.assertEqual(update.author_id, self.staff.id)

    def test_every_status_change_is_allowed_or_refused_correctly(self):
        allowed = {("Open", "In Progress"), ("In Progress", "Resolved"),
                   ("Resolved", "Closed"), ("Resolved", "In Progress")}
        names = ("Open", "In Progress", "Resolved", "Closed")
        for old in names[:3]:
            for new in names:
                with self.subTest(old=old, new=new):
                    self.set_status(self.mine, old)
                    response = self.post_update(self.mine, "A note.", new, current_status=old)
                    if (old, new) in allowed:
                        self.assertEqual(response.status_code, 201)
                    else:
                        self.assertEqual(response.status_code, 400)
                        self.assertIn("new_status", response.get_json()["errors"])
                    db.session.expire_all()
                    self.assertEqual(self.mine.status.name, new if (old, new) in allowed else old)

    def test_a_closed_complaint_cannot_be_changed(self):
        self.set_status(self.mine, "Closed")
        for new_status in (None, "Open", "In Progress"):
            response = self.post_update(self.mine, "Again", new_status, current_status="Closed")
            self.assertEqual(response.status_code, 409)
        self.assert_unchanged(self.mine, "Closed")

    def test_resolved_needs_a_note(self):
        self.set_status(self.mine, "In Progress")
        response = self.post_update(self.mine, "   ", "Resolved", current_status="In Progress")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.get_json()["errors"]), {"note"})
        self.assert_unchanged(self.mine, "In Progress")

    def test_invalid_input_is_400_and_saves_nothing(self):
        cases = [
            ({"note": "", "new_status": None}, {"note"}),
            ({"note": " \n\t ", "new_status": ""}, {"note"}),
            ({"note": "x" * 1001}, {"note"}),
            ({"note": 5}, {"note"}),
            ({"note": "ok", "new_status": "Deleted"}, {"new_status"}),
            ({"note": "ok", "new_status": ["Closed"]}, {"new_status"}),
        ]
        for body, fields in cases:
            with self.subTest(body=str(body)[:60]):
                response = self.client.post(
                    self.url(self.mine, updates=True), json={**body, "current_status": "Open"})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(set(response.get_json()["errors"]), fields)
        for data in ("not json", "[]", "null"):
            response = self.client.post(self.url(self.mine, updates=True), data=data,
                                        content_type="application/json")
            self.assertEqual(response.status_code, 400)
        self.assert_unchanged(self.mine)

    def test_note_of_exactly_1000_characters_is_accepted(self):
        self.assertEqual(self.post_update(self.mine, "x" * 1000).status_code, 201)

    def test_old_page_gets_409_and_changes_nothing(self):
        self.set_status(self.mine, "In Progress")
        for current_status in ("Open", None):
            response = self.post_update(self.mine, "A note.", current_status=current_status)
            self.assertEqual(response.status_code, 409)
        self.assert_unchanged(self.mine, "In Progress")

    def test_complaints_of_others_cannot_be_updated(self):
        for complaint in (self.theirs, self.unassigned):
            response = self.post_update(complaint, "Hello", "In Progress")
            self.assertEqual(response.status_code, 404)
            self.assert_unchanged(complaint)

    def test_author_cannot_be_chosen_by_the_browser(self):
        self.client.post(self.url(self.mine, updates=True), json={
            "note": "Hello", "current_status": "Open",
            "author_id": self.admin.id, "complaint_id": self.theirs.id,
        })
        self.assertEqual(self.mine.updates[-1].author_id, self.staff.id)
        self.assert_unchanged(self.theirs)

    def test_everything_is_undone_if_saving_fails(self):
        error = OperationalError("COMMIT", {}, Exception("connection lost"))
        with mock.patch.object(db.session, "commit", side_effect=error):
            response = self.post_update(self.mine, "A note.", "In Progress")
        self.assertEqual(response.status_code, 500)
        self.assert_unchanged(self.mine)
        self.assertEqual(self.count(ComplaintUpdate), 0)
        self.assertEqual(self.count(Complaint), 3)

    def test_the_student_sees_the_staff_update(self):
        self.post_update(self.mine, "We are on it.", "In Progress")
        self.login_as("uid-student-a")
        complaint = self.client.get(
            f"/api/student/complaints/{self.mine.id}").get_json()["complaint"]
        self.assertEqual(complaint["status"], "In Progress")
        self.assertEqual(complaint["assigned_to"], "Sara Malik")
        self.assertEqual(complaint["updates"][-1]["note"], "We are on it.")


# ===========================================================================
# GET /api/me: the login page asks which pages to open
# ===========================================================================
class CurrentUserTest(StaffApiTestCase):

    def test_role_comes_from_the_database(self):
        for uid, role in (("uid-student-a", "Student"), ("uid-staff", "Staff"),
                          ("uid-admin", "Admin")):
            self.login_as(uid)
            response = self.client.get("/api/me?role=Admin")
            self.assertEqual(response.status_code, 200)
            user = response.get_json()["user"]
            self.assertEqual(set(user), {"full_name", "email", "role"})
            self.assertEqual(user["role"], role)
            self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_not_logged_in_is_401_and_unknown_is_403(self):
        self.assertEqual(self.client.get("/api/me").status_code, 401)
        self.login_as("uid-nobody")
        self.assertEqual(self.client.get("/api/me").status_code, 403)
