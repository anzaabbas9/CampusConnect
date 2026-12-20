"""
tests/test_admin_user_edit.py

Purpose: Automated tests for the details of one user and for changing the name,
role and department (app/routes/admin_users.py).

Uses an in-memory SQLite database, never the real PostgreSQL database. The
login and the Firebase account check are simulated (see test_admin_api.py).
"""

from unittest import mock

from firebase_admin import auth
from sqlalchemy.exc import OperationalError

from app.assign import assign_complaint
from app.extensions import db
from app.models import Assignment, Complaint, ComplaintUpdate, User
from test_admin_api import ADMIN_ONLY, AdminApiTestCase

URL = "/api/admin/users"


class UserEditTestCase(AdminApiTestCase):
    """student_a and other_staff are not part of any complaint."""

    def setUp(self):
        super().setUp()
        self.hostel = self.department("Hostel Management")
        self.login_as("uid-admin")

    def url(self, user):
        return f"{URL}/{user.id}"

    def get(self, user):
        return self.client.get(self.url(user)).get_json()["user"]

    def save(self, user, **body):
        return self.client.patch(self.url(user), json={"full_name": user.full_name, **body})

    def values(self, user):
        """Everything in the users row."""
        db.session.expire_all()
        return {c.name: getattr(user, c.name) for c in User.__table__.columns}

    def assert_refused(self, user, status_code, field, **body):
        before = self.values(user)
        response = self.save(user, **{"full_name": "Half Saved", **body})
        self.assertEqual(response.status_code, status_code, body)
        self.assertEqual(list(response.get_json()["errors"]), [field])
        self.assertEqual(self.values(user), before)  # not half saved
        return response.get_json()["errors"][field]


class UserDetailTest(UserEditTestCase):

    def test_student(self):
        user = self.get(self.student_a)
        self.assertEqual(
            (user["full_name"], user["email"], user["role"], user["department"],
             user["department_id"], user["account"], user["editable"], user["role_locked"]),
            ("Ayesha Khan", "uid-student-a@uni.test", "Student", None, None, "Active", True, None))
        self.assertEqual(len(user["departments"]), 5)

    def test_admin_is_view_only(self):
        user = self.get(self.admin)
        self.assertEqual((user["role"], user["editable"]), ("Admin", False))
        self.assertNotIn("departments", user)

    def test_uid_is_not_sent(self):
        text = self.client.get(self.url(self.student_a)).get_data(as_text=True)
        self.assertNotIn("firebase_uid", text)
        self.assertNotIn('"uid-student-a"', text)

    def test_missing_users_are_404(self):
        for user_id in (0, 999, 99999999999999):
            for method in ("GET", "PATCH"):
                response = self.client.open(f"{URL}/{user_id}", method=method, json={})
                self.assertEqual(response.status_code, 404, (method, user_id))


class EditUserTest(UserEditTestCase):

    def test_correct_the_name(self):
        for user in (self.student_a, self.staff):
            before = self.values(user)
            response = self.save(user, full_name="  New   Name ", department_id=user.department_id)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.get_json()["user"]["full_name"], "New Name")
            self.assertEqual(self.values(user), {**before, "full_name": "New Name"})

    def test_change_the_department_of_staff(self):
        response = self.save(self.other_staff, department_id=self.hostel.id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["user"]["department"], "Hostel Management")
        self.assertEqual(self.values(self.other_staff)["department_id"], self.hostel.id)

    def test_department_is_locked_until_every_assigned_complaint_is_closed(self):
        complaint = self.add_complaint(self.student_b)
        assign_complaint(complaint.id, self.staff)
        for status in ("Open", "In Progress", "Resolved"):
            complaint.status = self.status(status)
            db.session.commit()
            text = self.assert_refused(self.staff, 409, "department_id", department_id=self.hostel.id)
            self.assertIn("(1). Please reassign them first", text)
        # The name can still be corrected.
        self.assertEqual(self.save(self.staff, full_name="Sara M", department_id=self.cs.id)
                         .status_code, 200)
        complaint.status = self.status("Closed")
        db.session.commit()
        self.assertEqual(self.save(self.staff, department_id=self.hostel.id).status_code, 200)

    def test_invalid_names(self):
        for name in (None, "", "   ", "123", 5, "x" * 101):
            self.assert_refused(self.student_a, 400, "full_name", full_name=name)

    def test_invalid_departments(self):
        for department_id in (None, "", "abc", 0, 999, True, 99999999999999):
            self.assert_refused(self.staff, 400, "department_id", department_id=department_id)

    def test_a_student_cannot_have_a_department(self):
        self.assert_refused(self.student_a, 400, "department_id", department_id=self.cs.id)

    def test_body_that_is_not_an_object(self):
        for body in ("not json", "[]", "null"):
            response = self.client.patch(self.url(self.student_a), data=body,
                                         content_type="application/json")
            self.assertEqual(response.status_code, 400)

    def test_email_uid_and_other_fields_never_change(self):
        before = self.values(self.student_a)
        response = self.save(self.student_a, email="new@uni.test", firebase_uid="uid-new", id=999,
                             password="made-up", created_at="2020-01-01", account="Inactive")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.values(self.student_a), before)

    def test_database_error_saves_nothing(self):
        before = self.values(self.other_staff)
        error = OperationalError("UPDATE secret", {}, Exception("connection lost"))
        with mock.patch.object(db.session, "commit", side_effect=error):
            response = self.save(self.other_staff, full_name="Half Saved", role="Student")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret", response.get_data(as_text=True))
        self.assertEqual(self.values(self.other_staff), before)


class ChangeRoleTest(UserEditTestCase):

    def test_student_to_staff(self):
        before = self.values(self.student_a)
        response = self.save(self.student_a, role="Staff", department_id=self.cs.id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.values(self.student_a),
                         {**before, "role": "Staff", "department_id": self.cs.id})
        self.login_as("uid-student-a")
        self.assertEqual(self.client.get("/api/staff/complaints").status_code, 200)
        self.assertEqual(self.client.get("/api/student/complaints").status_code, 403)

    def test_staff_to_student_clears_the_department(self):
        before = self.values(self.other_staff)
        self.assertEqual(self.save(self.other_staff, role="Student").status_code, 200)
        self.assertEqual(self.values(self.other_staff),
                         {**before, "role": "Student", "department_id": None})
        self.login_as("uid-staff-2")
        self.assertEqual(self.client.get("/api/student/complaints").status_code, 200)
        self.assertEqual(self.client.get("/api/staff/complaints").status_code, 403)

    def test_department_rules(self):
        self.assert_refused(self.student_a, 400, "department_id", role="Staff")
        self.assert_refused(self.student_a, 400, "department_id", role="Staff", department_id=999)
        self.assert_refused(self.other_staff, 400, "department_id", role="Student",
                            department_id=self.cs.id)

    def test_nobody_can_become_an_admin(self):
        for user in (self.student_a, self.other_staff):
            for role in ("Admin", "admin", "Owner", "student", "", None, 5, ["Staff"]):
                for department_id in (None, self.cs.id):
                    self.assert_refused(user, 400, "role", role=role, department_id=department_id)

    def test_refused_with_a_submitted_complaint(self):
        self.add_complaint(self.student_a)
        text = self.assert_refused(self.student_a, 409, "role", role="Staff", department_id=self.cs.id)
        self.assertIn("history: 1 submitted complaint.", text)
        self.assertEqual(self.get(self.student_a)["role_locked"], text)
        self.assertEqual(self.save(self.student_a, full_name="Ayesha K").status_code, 200)

    def test_refused_with_assignments_also_earlier_ones(self):
        complaint = self.add_complaint(self.student_b, status="Open")
        assign_complaint(complaint.id, self.staff)
        self.assertIn("1 assignment.", self.assert_refused(self.staff, 409, "role", role="Student"))
        assign_complaint(complaint.id, self.other_staff)  # only history for self.staff now
        self.assertIn("1 assignment.", self.assert_refused(self.staff, 409, "role", role="Student"))

    def test_refused_when_the_user_assigned_a_complaint_to_somebody(self):
        assign_complaint(self.add_complaint(self.student_b).id, self.staff, assigned_by=self.other_staff)
        self.assert_refused(self.other_staff, 409, "role", role="Student")

    def test_refused_with_complaint_updates(self):
        complaint = self.add_complaint(self.student_b)
        for note in ("One", "Two"):
            db.session.add(ComplaintUpdate(complaint=complaint, author=self.other_staff, note=note))
        db.session.commit()
        self.assertIn("2 complaint updates.",
                      self.assert_refused(self.other_staff, 409, "role", role="Student"))

    def test_the_same_role_is_always_possible(self):
        self.add_complaint(self.student_a)
        self.assertEqual(self.save(self.student_a, role="Student").status_code, 200)

    def test_an_old_page_does_not_change_the_role_back(self):
        """The page sends the role only if the admin has changed it."""
        self.save(self.student_a, role="Staff", department_id=self.cs.id)
        self.assert_refused(self.student_a, 400, "department_id")
        self.assertEqual(self.values(self.student_a)["role"], "Staff")

    def test_firebase_is_not_changed(self):
        with mock.patch.object(auth, "update_user") as update, \
                mock.patch.object(auth, "set_custom_user_claims") as claims:
            self.save(self.student_a, role="Staff", department_id=self.cs.id)
        update.assert_not_called()
        claims.assert_not_called()

    def test_role_changes_while_the_student_submits_a_complaint(self):
        """The login check still saw a student; then an admin changed the role."""
        before = self.count(Complaint)
        self.login_as("uid-student-a")
        real_refresh = db.session.refresh

        def refresh(user, **kwargs):
            self.assertEqual(kwargs, {"with_for_update": {"read": True}})
            db.session.execute(User.__table__.update().where(User.id == user.id).values(
                role="Staff", department_id=self.cs.id))
            real_refresh(user, **kwargs)
        with mock.patch.object(db.session, "refresh", side_effect=refresh):
            response = self.post_complaint(self.valid_body())
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.count(Complaint), before)


class AccessTest(UserEditTestCase):

    def test_only_admins(self):
        before = self.values(self.student_b)
        for uid, status_code in ((None, 401), ("uid-nobody", 403), ("uid-student-a", 403),
                                 ("uid-student-b", 403), ("uid-staff", 403)):
            self.login_as(uid)
            for method in ("GET", "PATCH"):
                with self.subTest(uid=uid, method=method):
                    response = self.client.open(
                        self.url(self.student_b), method=method, headers={"X-Role": "Admin"},
                        json={"full_name": "Hacked", "role": "Staff", "department_id": self.cs.id})
                    self.assertEqual(response.status_code, status_code)
        self.assertEqual(response.get_json(), ADMIN_ONLY)
        self.assertEqual(self.values(self.student_b), before)

    def test_admins_cannot_be_changed(self):
        other_admin = self.add_user("uid-admin-2", "Other Admin", "Admin")
        db.session.commit()
        for user in (self.admin, other_admin):
            before = self.values(user)
            for body in ({}, {"role": "Student"}, {"role": "Staff", "department_id": self.cs.id}):
                response = self.save(user, full_name="Hacked", **body)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.get_json(), {"error": "Admin accounts cannot be changed here."})
            self.assertEqual(self.values(user), before)

    def test_complaint_history_stays_the_same(self):
        complaint = self.add_complaint(self.student_a)
        assign_complaint(complaint.id, self.staff, assigned_by=self.admin)
        before = [self.count(m) for m in (Complaint, Assignment, ComplaintUpdate)]
        self.save(self.student_a, full_name="New Name")
        self.save(self.staff, full_name="New Staff", department_id=self.cs.id)
        self.assertEqual([self.count(m) for m in (Complaint, Assignment, ComplaintUpdate)], before)
        self.assertEqual((complaint.student, complaint.assignments[0].staff),
                         (self.student_a, self.staff))
