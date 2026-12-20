"""
tests/test_admin_staff.py

Purpose: Automated tests for the Admin staff list, staff details and the edit
form (app/routes/admin.py).

Uses an in-memory SQLite database, never the real PostgreSQL database. The
login and the Firebase account check are simulated (see test_admin_api.py).
"""

from app.assign import assign_complaint
from app.extensions import db
from test_admin_api import AdminApiTestCase

URL = "/api/admin/staff"


class AdminStaffTestCase(AdminApiTestCase):

    def setUp(self):
        super().setUp()
        self.hostel = self.department("Hostel Management")
        self.complaint = self.add_complaint(self.student_a, "Printer is broken")
        assign_complaint(self.complaint.id, self.staff, assigned_by=self.admin)
        self.login_as("uid-admin")

    def url(self, user):
        return f"{URL}/{user.id}"

    def get(self, user):
        return self.client.get(self.url(user)).get_json()["staff"]

    def save(self, user, name="Sara Malik", department=None, **extra):
        return self.client.patch(self.url(user), json={
            "full_name": name, "department_id": (department or self.cs).id, **extra})

    def assert_user(self, user, name, department):
        db.session.expire_all()
        self.assertEqual((user.full_name, user.department), (name, department))


class AdminStaffReadTest(AdminStaffTestCase):

    def test_list(self):
        self.inactive = {"uid-staff-2"}
        data = self.client.get(URL).get_json()
        self.assertEqual(
            [(s["full_name"], s["email"], s["department"]["name"], s["account"],
              s["active_complaints"]) for s in data["staff"]],
            [("Sara Malik", "uid-staff@uni.test", "Computer Science", "Active", 1),
             ("Usman Tariq", "uid-staff-2@uni.test", "Computer Science", "Disabled", 0)])
        self.assertEqual(len(data["departments"]), 5)

    def test_only_open_and_in_progress_complaints_count_as_active(self):
        for status, expected in (("In Progress", 1), ("Resolved", 0), ("Closed", 0)):
            self.complaint.status = self.status(status)
            db.session.commit()
            self.assertEqual(self.get(self.staff)["active_complaints"], expected, status)

    def test_list_still_works_when_firebase_cannot_be_asked(self):
        self.inactive = None
        accounts = {s["account"] for s in self.client.get(URL).get_json()["staff"]}
        self.assertEqual(accounts, {"Unknown"})

    def test_details_show_current_and_earlier_assignments(self):
        assign_complaint(self.complaint.id, self.other_staff, assigned_by=self.admin)
        for user, is_current in ((self.staff, False), (self.other_staff, True)):
            (assignment,) = self.get(user)["assignments"]
            self.assertEqual(assignment["unassigned_at"] is None, is_current)
            self.assertEqual(
                (assignment["complaint_id"], assignment["title"], assignment["status"],
                 assignment["assigned_by"]),
                (self.complaint.id, "Printer is broken", "Open", "Admin User"))

    def test_students_admins_and_missing_users_are_404(self):
        for user_id in (self.student_a.id, self.admin.id, 999, 99999999999999):
            for method in ("GET", "PATCH"):
                with self.subTest(user=user_id, method=method):
                    response = self.client.open(f"{URL}/{user_id}", method=method, json={
                        "full_name": "New Name", "department_id": self.cs.id})
                    self.assertEqual(response.status_code, 404)
        self.assert_user(self.student_a, "Ayesha Khan", None)


class AdminStaffEditTest(AdminStaffTestCase):

    def test_correct_the_name(self):
        response = self.save(self.staff, "  Sara   Malik Khan ")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["staff"]["full_name"], "Sara Malik Khan")
        self.assert_user(self.staff, "Sara Malik Khan", self.cs)

    def test_change_the_department(self):
        response = self.save(self.other_staff, "Usman Tariq", self.hostel)
        self.assertEqual(response.status_code, 200)
        self.assert_user(self.other_staff, "Usman Tariq", self.hostel)
        # From now on only complaints of the new department are possible.
        response = self.client.post(
            f"/api/admin/complaints/{self.complaint.id}/assignments",
            json={"staff_id": self.other_staff.id})
        self.assertEqual(response.status_code, 400)

    def test_department_is_locked_until_every_assigned_complaint_is_closed(self):
        for status in ("Open", "In Progress", "Resolved"):
            self.complaint.status = self.status(status)
            db.session.commit()
            response = self.save(self.staff, "New Name", self.hostel)
            self.assertEqual(response.status_code, 409, status)
            self.assertIn("reassign them first", response.get_json()["errors"]["department_id"])
            self.assert_user(self.staff, "Sara Malik", self.cs)  # not half saved
        self.complaint.status = self.status("Closed")
        db.session.commit()
        self.assertEqual(self.save(self.staff, department=self.hostel).status_code, 200)

    def test_reassigned_complaints_do_not_lock_the_department(self):
        assign_complaint(self.complaint.id, self.other_staff)
        self.assertEqual(self.save(self.staff, department=self.hostel).status_code, 200)

    def test_invalid_values_are_400(self):
        good = {"full_name": "Sara Malik", "department_id": self.cs.id}
        cases = [("full_name", value) for value in (None, "", "   ", "123", 5, "x" * 101)]
        cases += [("department_id", value) for value in (None, "", "abc", 0, 999, True)]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                response = self.client.patch(self.url(self.staff), json={**good, field: value})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(list(response.get_json()["errors"]), [field])
        for body in ("not json", "[]", "null"):
            response = self.client.patch(self.url(self.staff), data=body,
                                         content_type="application/json")
            self.assertEqual(response.status_code, 400)
        self.assert_user(self.staff, "Sara Malik", self.cs)

    def test_other_fields_are_ignored(self):
        self.save(self.staff, role="Admin", email="new@uni.test", firebase_uid="uid-new", id=999)
        db.session.expire_all()
        self.assertEqual((self.staff.role, self.staff.email, self.staff.firebase_uid),
                         ("Staff", "uid-staff@uni.test", "uid-staff"))

    def test_other_roles_cannot_edit_staff(self):
        for uid, status_code in (("uid-student-a", 403), ("uid-staff", 403), (None, 401)):
            self.login_as(uid)
            self.assertEqual(self.save(self.staff, "Hacked").status_code, status_code)
        self.assert_user(self.staff, "Sara Malik", self.cs)
