"""
tests/test_assign_complaint.py

Purpose: Automated tests for assigning complaints to staff (app/assign.py),
both the function and the "assign-complaint" command.

Uses an in-memory SQLite database, never the real PostgreSQL database.
"""

from datetime import datetime
from unittest import mock

from sqlalchemy import select

from app import assign
from app.assign import AssignmentError, assign_complaint
from app.extensions import db
from app.models import Assignment
from test_student_api import StudentApiTestCase


class AssignComplaintTest(StudentApiTestCase):

    def setUp(self):
        super().setUp()
        self.complaint = self.add_complaint(self.student_a)

    def history(self):
        db.session.expire_all()
        return db.session.scalars(select(Assignment).order_by(Assignment.id)).all()

    def run_command(self, *args):
        return self.app.test_cli_runner().invoke(args=["assign-complaint", *map(str, args)])

    def test_first_assignment(self):
        assign_complaint(self.complaint.id, self.staff, assigned_by=self.admin)
        (assignment,) = self.history()
        self.assertEqual(assignment.staff_id, self.staff.id)
        self.assertEqual(assignment.assigned_by_id, self.admin.id)
        self.assertIsNone(assignment.unassigned_at)
        self.assertGreater(self.complaint.updated_at, datetime(2026, 11, 20, 9, 0))

    def test_reassignment_keeps_the_history(self):
        assign_complaint(self.complaint.id, self.staff)
        assign_complaint(self.complaint.id, self.other_staff)
        old, new = self.history()
        self.assertEqual((old.staff_id, new.staff_id), (self.staff.id, self.other_staff.id))
        self.assertIsNotNone(old.unassigned_at)
        self.assertIsNone(new.unassigned_at)

    def test_same_staff_member_again_changes_nothing(self):
        assign_complaint(self.complaint.id, self.staff)
        assign_complaint(self.complaint.id, self.staff)
        self.assertEqual(len(self.history()), 1)

    def test_rules(self):
        hostel = self.add_user("uid-hostel", "Hina Raza", "Staff",
                               self.department("Hostel Management"))
        closed = self.add_complaint(self.student_a, status="Closed")
        cases = [
            (999, self.staff, None, "does not exist"),
            (closed.id, self.staff, None, "is closed"),
            (self.complaint.id, self.student_b, None, "Staff user"),
            (self.complaint.id, self.admin, None, "Staff user"),
            (self.complaint.id, hostel, None, "belongs to Computer Science"),
            (self.complaint.id, self.staff, self.student_a, "Only Staff or Admin"),
        ]
        for complaint_id, staff, assigned_by, message in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(AssignmentError, message):
                    assign_complaint(complaint_id, staff, assigned_by)
                self.assertEqual(self.history(), [])

    def test_command(self):
        result = self.run_command(self.complaint.id, "UID-Staff@uni.test")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("is assigned to Sara Malik (Computer Science)", result.output)
        self.assertEqual(self.history()[0].staff_id, self.staff.id)

    def test_command_refuses_a_disabled_account(self):
        with mock.patch.object(assign, "inactive_firebase_uids", return_value={"uid-staff"}):
            result = self.run_command(self.complaint.id, "uid-staff@uni.test")
        self.assertEqual(result.exit_code, 1)
        self.assertIn("disabled or deleted", result.output)
        self.assertEqual(self.history(), [])

    def test_command_explains_problems(self):
        for email, message in (("nobody@uni.test", "no user with the e-mail"),
                               ("uid-student-a@uni.test", "Staff user")):
            result = self.run_command(self.complaint.id, email)
            self.assertEqual(result.exit_code, 1)
            self.assertIn(message, result.output)
            self.assertIn("Nothing was changed.", result.output)
        self.assertEqual(self.history(), [])
