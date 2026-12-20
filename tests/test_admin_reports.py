"""
tests/test_admin_reports.py

Purpose: Automated tests for the report (app/routes/admin_reports.py).

Run from the project root, inside the activated virtual environment:
    python -m pytest

They use an in-memory SQLite database and a simulated login, never the real
database or real Firebase. Who may use the API (401, 403) is tested for every
Admin address in test_admin_api.py.
"""

from datetime import datetime, timedelta
from unittest import mock

from sqlalchemy.exc import OperationalError

from app.extensions import db
from app.models import Assignment, Complaint, ComplaintUpdate
from test_admin_api import AdminApiTestCase

URL = "/api/admin/reports"
START = datetime(2026, 11, 20, 9, 0)  # UTC, like every time in the database


class ReportTestCase(AdminApiTestCase):

    def setUp(self):
        super().setUp()
        self.login_as("uid-admin")

    def report(self, **dates):
        """dates: first="2026-12-01", last="2026-12-20"."""
        names = {"first": "from", "last": "to"}
        response = self.client.get(
            URL, query_string={names[key]: value for key, value in dates.items()})
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def department_row(self, report, name):
        return next(d for d in report["departments"] if d["name"] == name)

    def assign(self, complaint, *staff):
        """One assignment after the other. Only the last one is current."""
        for number, person in enumerate(staff):
            start = complaint.created_at + timedelta(hours=number)
            is_last = number == len(staff) - 1
            db.session.add(Assignment(
                complaint=complaint, staff=person, assigned_at=start,
                unassigned_at=None if is_last else start + timedelta(hours=1)))
        db.session.commit()

    def change_status(self, complaint, old, new, days):
        """A status change, this many days after the complaint was submitted."""
        db.session.add(ComplaintUpdate(
            complaint=complaint, author=self.staff, note="Work on it.",
            old_status=self.status(old), new_status=self.status(new),
            created_at=complaint.created_at + timedelta(days=days)))
        complaint.status = self.status(new)
        db.session.commit()


class CountTest(ReportTestCase):

    def test_summary_departments_and_categories_fit_together(self):
        lab = self.category("Computer Science", "Lab equipment issue")
        hostel = self.category("Hostel Management", "Other")
        self.add_complaint(self.student_a, category=lab)
        self.add_complaint(self.student_b, category=lab, status="In Progress")
        self.add_complaint(self.student_a, category=hostel, status="Closed")
        self.add_complaint(self.student_b, status="Resolved")

        report = self.report()

        summary = report["summary"]
        self.assertEqual(summary["total"], 4)
        self.assertEqual(summary["by_status"],
                         {"Open": 1, "In Progress": 1, "Resolved": 1, "Closed": 1})
        self.assertEqual(self.department_row(report, "Computer Science"), {
            "name": "Computer Science", "total": 3, "unassigned": 3,
            "by_status": {"Open": 1, "In Progress": 1, "Resolved": 1, "Closed": 0}})
        # Highest number first; only categories that were used.
        self.assertEqual(report["categories"], [
            {"name": "Lab equipment issue", "department": "Computer Science", "total": 2},
            {"name": "Software or internet issue", "department": "Computer Science", "total": 1},
            {"name": "Other", "department": "Hostel Management", "total": 1}])
        for table in (report["departments"], report["categories"]):
            self.assertEqual(sum(row["total"] for row in table), 4)

    def test_departments_without_complaints_are_listed_with_zero(self):
        self.add_complaint(self.student_a)
        report = self.report()
        self.assertEqual(
            [d["name"] for d in report["departments"]],
            ["Accounts & Finance", "Administration", "Computer Science",
             "Examination Office", "Hostel Management"])
        self.assertEqual(self.department_row(report, "Administration")["total"], 0)

    def test_same_category_name_in_two_departments_is_not_mixed(self):
        self.add_complaint(self.student_a, category=self.category("Computer Science", "Other"))
        self.add_complaint(self.student_a, category=self.category("Administration", "Other"))
        self.assertEqual(
            [(c["department"], c["name"], c["total"]) for c in self.report()["categories"]],
            [("Administration", "Other", 1), ("Computer Science", "Other", 1)])

    def test_assignment_history_does_not_count_a_complaint_twice(self):
        reassigned = self.add_complaint(self.student_a)
        self.assign(reassigned, self.staff, self.other_staff, self.staff, self.other_staff)
        self.add_complaint(self.student_b)  # nobody works on this one

        report = self.report()

        self.assertEqual(self.count(Assignment), 4)
        department = self.department_row(report, "Computer Science")
        for numbers in (report["summary"], department):
            self.assertEqual(numbers["total"], 2)
            self.assertEqual(numbers["by_status"]["Open"], 2)
            self.assertEqual(numbers["unassigned"], 1)
        self.assertEqual([c["total"] for c in report["categories"]], [2])

    def test_only_earlier_assignments_means_not_assigned(self):
        complaint = self.add_complaint(self.student_a)
        self.assign(complaint, self.staff, self.other_staff)
        for assignment in complaint.assignments:
            assignment.unassigned_at = START + timedelta(days=2)
        db.session.commit()
        summary = self.report()["summary"]
        self.assertEqual((summary["total"], summary["unassigned"]), (1, 1))

    def test_without_dates_the_numbers_are_those_of_the_dashboard(self):
        self.assign(self.add_complaint(self.student_a), self.staff, self.other_staff)
        self.add_complaint(self.student_b, status="Closed")
        dashboard = self.client.get("/api/admin/dashboard").get_json()
        summary = self.report()["summary"]
        for name in ("total", "by_status", "unassigned"):
            self.assertEqual(summary[name], dashboard[name], name)

    def test_no_complaints(self):
        report = self.report()
        self.assertEqual(report["summary"], {
            "total": 0, "unassigned": 0, "average_days": None, "resolved": 0,
            "by_status": {"Open": 0, "In Progress": 0, "Resolved": 0, "Closed": 0}})
        self.assertEqual(len(report["departments"]), 5)
        self.assertEqual(report["categories"], [])


class ResolutionTimeTest(ReportTestCase):

    def average(self, **dates):
        summary = self.report(**dates)["summary"]
        return summary["average_days"], summary["resolved"]

    def test_average_of_resolved_and_closed_complaints(self):
        first = self.add_complaint(self.student_a)
        self.change_status(first, "Open", "In Progress", days=1)
        self.change_status(first, "In Progress", "Resolved", days=2)
        second = self.add_complaint(self.student_b)
        self.change_status(second, "In Progress", "Resolved", days=5)
        self.change_status(second, "Resolved", "Closed", days=30)  # closing is not resolving
        self.add_complaint(self.student_b)  # still open: not part of the average
        self.assertEqual(self.average(), (3.5, 2))

    def test_reopened_complaint_uses_the_latest_resolved(self):
        complaint = self.add_complaint(self.student_a)
        self.assign(complaint, self.staff, self.other_staff)  # history changes nothing
        self.change_status(complaint, "In Progress", "Resolved", days=2)
        self.change_status(complaint, "Resolved", "In Progress", days=3)
        self.assertEqual(self.average(), (None, 0))  # not resolved at the moment
        self.change_status(complaint, "In Progress", "Resolved", days=8)
        self.assertEqual(self.average(), (8.0, 1))

    def test_average_belongs_to_the_period(self):
        early = self.add_complaint(self.student_a)
        self.change_status(early, "In Progress", "Resolved", days=1)
        late = self.add_complaint(self.student_a, created_at=START + timedelta(days=20))
        self.change_status(late, "In Progress", "Resolved", days=6)
        self.assertEqual(self.average(first="2026-12-01"), (6.0, 1))
        self.assertEqual(self.average(last="2026-11-30"), (1.0, 1))


class PeriodTest(ReportTestCase):

    def total(self, **dates):
        return self.report(**dates)["summary"]["total"]

    def test_days_start_and_end_at_midnight_in_pakistan(self):
        """Pakistan is 5 hours ahead: 10 December there is
        9 December 19:00 to 10 December 19:00 in UTC."""
        for created_at in (
            datetime(2026, 12, 9, 18, 59, 59),  # 9 December, 23:59:59 in Pakistan
            datetime(2026, 12, 9, 19, 0, 0),  # 10 December, 00:00:00
            datetime(2026, 12, 10, 18, 59, 59),  # 10 December, 23:59:59
            datetime(2026, 12, 10, 19, 0, 0),  # 11 December, 00:00:00
        ):
            self.add_complaint(self.student_a, created_at=created_at)
        self.assertEqual(self.total(first="2026-12-10", last="2026-12-10"), 2)
        self.assertEqual(self.total(first="2026-12-10"), 3)
        self.assertEqual(self.total(last="2026-12-10"), 3)
        self.assertEqual(self.total(), 4)

    def test_period_uses_the_submission_date_and_the_current_status(self):
        complaint = self.add_complaint(self.student_a)  # 20 November
        self.change_status(complaint, "In Progress", "Resolved", days=20)  # December
        self.assertEqual(self.total(first="2026-12-01"), 0)
        november = self.report(first="2026-11-01", last="2026-11-30")["summary"]
        self.assertEqual(november["by_status"]["Resolved"], 1)

    def test_departments_stay_in_the_list_when_the_period_is_empty(self):
        self.add_complaint(self.student_a)
        report = self.report(first="2030-01-01", last="2030-01-31")
        self.assertEqual([d["total"] for d in report["departments"]], [0] * 5)

    def test_empty_dates_mean_all_complaints(self):
        self.add_complaint(self.student_a)
        self.assertEqual(self.total(first="", last="  "), 1)

    def test_dates_that_are_not_valid(self):
        for value in ("abc", "2026-02-30", "20.12.2026", "1999-12-31", "2101-01-01",
                      "9999-12-31", "0001-01-01", "2026-12-20\x00", "' OR 1=1 --"):
            for name, label in (("from", "From"), ("to", "To")):
                with self.subTest(name=name, value=value):
                    response = self.client.get(URL, query_string={name: value})
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(response.get_json(),
                                     {"error": f'The "{label}" date is not valid.'})

    def test_from_after_to(self):
        response = self.client.get(f"{URL}?from=2026-12-02&to=2026-12-01")
        self.assertEqual(response.status_code, 400)
        self.assertIn("must not be after", response.get_json()["error"])


class SafetyTest(ReportTestCase):

    def test_report_names_no_person_and_changes_nothing(self):
        self.assign(self.add_complaint(self.student_a), self.staff)
        text = self.client.get(URL).get_data(as_text=True)
        for person in (self.student_a, self.staff, self.admin):
            self.assertNotIn(person.full_name, text)
            self.assertNotIn(person.email, text)
        for method in ("post", "put", "patch", "delete"):
            self.assertEqual(getattr(self.client, method)(URL).status_code, 405, method)
        self.assertEqual((self.count(Complaint), self.count(Assignment)), (1, 1))

    def test_database_errors_are_not_shown(self):
        error = OperationalError("SELECT secret", {}, Exception("password"))
        with mock.patch.object(db.session, "execute", side_effect=error):
            response = self.client.get(URL)
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret", response.get_data(as_text=True))
