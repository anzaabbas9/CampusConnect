"""
tests/test_admin_departments.py

Purpose: Automated tests for adding and renaming departments and categories
(app/routes/admin_departments.py).

Run from the project root, inside the activated virtual environment:
    python -m pytest

They use an in-memory SQLite database and a simulated login, never the real
database or real Firebase. Who may use the API (401, 403) is tested for every
Admin address in test_admin_api.py.
"""

from sqlalchemy import event
from sqlalchemy.exc import OperationalError

from app.assign import assign_complaint
from app.extensions import db
from app.models import Assignment, Category, Complaint, ComplaintUpdate, Department, User
from test_admin_api import AdminApiTestCase

URL = "/api/admin/departments"


class DepartmentsTestCase(AdminApiTestCase):

    def setUp(self):
        super().setUp()
        self.login_as("uid-admin")
        self.cs_id = self.cs.id

    def listed(self, name):
        """One department as the API shows it, or None."""
        departments = self.client.get(URL).get_json()["departments"]
        return next((d for d in departments if d["name"] == name), None)

    def names(self):
        """Every department and category with its ids, straight from the database."""
        db.session.expire_all()
        return (
            sorted((d.id, d.name) for d in db.session.query(Department)),
            sorted((c.id, c.name, c.department_id) for c in db.session.query(Category)),
        )

    def rename_department(self, name, confirmed=None, department_id=None):
        return self.client.patch(
            f"{URL}/{department_id or self.cs_id}", json={"name": name, "confirmed": confirmed}
        )

    def rename_category(self, category, name, **body):
        return self.client.patch(
            f"/api/admin/categories/{category.id}",
            json={"name": name, "confirmed": {"complaints": 0}, **body},
        )

    def assert_refused(self, response, status_code, text):
        self.assertEqual(response.status_code, status_code)
        self.assertIn(text, response.get_json()["errors"]["name"])


class ListTest(DepartmentsTestCase):

    def test_numbers_of_staff_categories_and_complaints(self):
        self.add_complaint(self.student_a)
        self.add_complaint(self.student_b, status="Closed")

        department = self.listed("Computer Science")

        self.assertEqual((department["staff"], department["complaints"]), (2, 2))
        self.assertEqual(
            [(c["name"], c["complaints"], c["can_rename"]) for c in department["categories"]],
            [("Classroom issue", 0, True), ("Lab equipment issue", 0, True),
             ("Software or internet issue", 2, True), ("Other", 0, False)])  # "Other" last
        hostel = self.listed("Hostel Management")
        self.assertEqual((hostel["staff"], hostel["complaints"]), (0, 0))


class AddDepartmentTest(DepartmentsTestCase):

    def test_new_department_has_the_category_other(self):
        with self.assertLogs(self.app.logger, "INFO") as logs:
            response = self.client.post(URL, json={"name": "  Main   Library "})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["department"]["name"], "Main Library")
        department = self.listed("Main Library")
        self.assertEqual([c["name"] for c in department["categories"]], ["Other"])
        self.assertIn(f"Admin {self.admin.id} added department", logs.output[0])

    def test_students_and_staff_forms_offer_it_at_once(self):
        self.client.post(URL, json={"name": "Library"})
        options = self.client.get("/api/admin/complaint-options").get_json()
        self.assertIn("Library", [d["name"] for d in options["departments"]])
        self.login_as("uid-student-a")
        options = self.client.get("/api/student/complaint-options").get_json()
        other = [c for c in options["categories"] if c["department"] == "Library"]
        self.assertEqual([c["name"] for c in other], ["Other"])
        response = self.post_complaint(self.valid_body(category_id=other[0]["id"]))
        self.assertEqual(response.status_code, 201)

    def test_no_department_without_its_category(self):
        """The category cannot be saved: the department must not stay behind."""
        before = self.names()
        inserted = []

        def department_saved(_mapper, _connection, department):
            inserted.append(department.name)

        def fail(*_):
            raise OperationalError("INSERT INTO categories", {}, Exception("connection lost"))

        event.listen(Department, "after_insert", department_saved)
        self.addCleanup(event.remove, Department, "after_insert", department_saved)
        event.listen(Category, "before_insert", fail)
        self.addCleanup(event.remove, Category, "before_insert", fail)
        with self.assertLogs(self.app.logger, "ERROR"):
            response = self.client.post(URL, json={"name": "Library"})

        self.assertEqual(response.status_code, 500)
        self.assertEqual(inserted, ["Library"])  # it was sent to the database ...
        self.assertEqual(self.names(), before)  # ... and taken back

    def test_same_name_is_refused(self):
        before = self.names()
        for name in ("Computer Science", "computer science", " COMPUTER   SCIENCE "):
            with self.subTest(name=name):
                self.assert_refused(self.client.post(URL, json={"name": name}), 409,
                                    'There is already a department "Computer Science"')
        self.assertEqual(self.names(), before)

    def test_bad_names_are_refused(self):
        before = self.names()
        category = self.category("Computer Science", "Classroom issue")
        requests = (("POST", URL), ("PATCH", f"{URL}/{self.cs_id}"),
                    ("POST", f"{URL}/{self.cs_id}/categories"),
                    ("PATCH", f"/api/admin/categories/{category.id}"))
        for method, url in requests:
            for body in (None, [], {}, {"name": None}, {"name": 5}, {"name": "   "},
                         {"name": "123"}, {"name": "x" * 101}):
                with self.subTest(request=f"{method} {url}", body=str(body)[:30]):
                    response = self.client.open(url, method=method, json=body)
                    self.assert_refused(response, 400, "name")
        self.assertEqual(self.names(), before)


class RenameDepartmentTest(DepartmentsTestCase):

    def test_rename_needs_the_right_numbers(self):
        self.add_complaint(self.student_a)
        before = self.names()
        right = {"staff": 2, "categories": 4, "complaints": 1}
        for confirmed in (None, True, {}, {"staff": 2}, {**right, "complaints": 0}):
            with self.subTest(confirmed=confirmed):
                response = self.rename_department("Computing", confirmed)
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.get_json()["affected"], right)
                self.assertEqual(self.names(), before)

        with self.assertLogs(self.app.logger, "INFO") as logs:
            response = self.rename_department("Computing", right)
        self.assertEqual(response.status_code, 200)
        self.assertIn("renamed department", logs.output[0])
        self.assertIsNone(self.listed("Computer Science"))

    def test_rename_changes_only_the_name(self):
        """Staff, categories, complaints, assignments and history stay."""
        complaint = self.add_complaint(self.student_a)
        assign_complaint(complaint.id, self.staff, self.admin)
        tables = (User, Complaint, Assignment, ComplaintUpdate)

        def rows():
            db.session.expire_all()
            return [db.session.execute(model.__table__.select()).all() for model in tables]

        before, (departments, categories) = rows(), self.names()
        response = self.rename_department(
            "Computing", {"staff": 2, "categories": 4, "complaints": 1})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(rows(), before)
        expected = sorted((i, "Computing" if i == self.cs_id else n) for i, n in departments)
        self.assertEqual(self.names(), (expected, categories))
        detail = self.client.get(f"/api/admin/complaints/{complaint.id}").get_json()
        self.assertEqual(detail["complaint"]["department"], "Computing")

    def test_name_of_another_department_is_refused(self):
        self.assert_refused(self.rename_department("hostel management"), 409,
                            'already a department "Hostel Management"')

    def test_own_name_can_get_other_capitals(self):
        response = self.rename_department(
            "Computer science", {"staff": 2, "categories": 4, "complaints": 0})
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(self.listed("Computer science"))

    def test_same_name_again_changes_nothing(self):
        before = self.names()
        self.assertEqual(self.rename_department("Computer Science").status_code, 200)
        self.assertEqual(self.names(), before)


class CategoriesTest(DepartmentsTestCase):

    def test_add_a_category(self):
        response = self.client.post(f"{URL}/{self.cs_id}/categories", json={"name": "Printing"})
        self.assertEqual(response.status_code, 201)
        self.assertIn("Printing", [c["name"] for c in self.listed("Computer Science")["categories"]])

    def test_category_names_are_unique_only_within_a_department(self):
        before = self.names()
        self.assert_refused(
            self.client.post(f"{URL}/{self.cs_id}/categories", json={"name": "classroom ISSUE"}),
            409, 'already has the category "Classroom issue"')
        category = self.category("Computer Science", "Classroom issue")
        self.assert_refused(self.rename_category(category, "other"), 409, 'category "Other"')
        self.assertEqual(self.names(), before)
        hostel = self.department("Hostel Management").id
        response = self.client.post(f"{URL}/{hostel}/categories", json={"name": "Classroom issue"})
        self.assertEqual(response.status_code, 201)

    def test_rename_needs_the_right_number_of_complaints(self):
        category = self.category("Computer Science", "Software or internet issue")
        complaint = self.add_complaint(self.student_a, category=category)
        response = self.rename_category(category, "Internet")  # says 0 complaints
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["affected"], {"complaints": 1})

        response = self.rename_category(category, "Internet", confirmed={"complaints": 1})
        self.assertEqual(response.status_code, 200)
        db.session.expire_all()
        self.assertEqual(complaint.category.name, "Internet")

    def test_other_cannot_be_renamed(self):
        before = self.names()
        other = self.category("Computer Science", "Other")
        self.assert_refused(self.rename_category(other, "Anything else"), 409, "cannot be renamed")
        self.assertEqual(self.names(), before)

    def test_category_cannot_move_to_another_department(self):
        category = self.category("Computer Science", "Classroom issue")
        hostel = self.department("Hostel Management").id
        response = self.rename_category(category, "Rooms", department_id=hostel, department=hostel)
        self.assertEqual(response.status_code, 200)
        db.session.expire_all()
        self.assertEqual((category.name, category.department_id), ("Rooms", self.cs_id))


class NotPossibleTest(DepartmentsTestCase):

    def test_unknown_numbers_are_404(self):
        body = {"name": "Library", "confirmed": {"complaints": 0}}
        for number in (0, 99999, 10 ** 30):
            for method, url in (("PATCH", f"{URL}/{number}"), ("POST", f"{URL}/{number}/categories"),
                                ("PATCH", f"/api/admin/categories/{number}")):
                with self.subTest(request=f"{method} {url}"):
                    self.assertEqual(self.client.open(url, method=method, json=body).status_code, 404)

    def test_nothing_can_be_deleted(self):
        before = self.names()
        category = self.category("Computer Science", "Classroom issue")
        for url in (URL, f"{URL}/{self.cs_id}", f"{URL}/{self.cs_id}/categories",
                    f"/api/admin/categories/{category.id}"):
            self.assertEqual(self.client.delete(url).status_code, 405)
        self.assertEqual(self.names(), before)


if __name__ == "__main__":
    import unittest
    unittest.main()
