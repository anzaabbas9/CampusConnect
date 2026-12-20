"""
tests/test_admin_complaints.py

Purpose: Automated tests for the Admin dashboard, complaint list, complaint
details and assignment (app/routes/admin.py).

Run from the project root, inside the activated virtual environment:
    python -m pytest

Uses an in-memory SQLite database, never the real PostgreSQL database. The
login and the Firebase account check are simulated (see test_admin_api.py).
"""

from datetime import datetime

from sqlalchemy import select

from app.assign import assign_complaint
from app.extensions import db
from app.models import Assignment, Complaint, ComplaintUpdate
from test_admin_api import AdminApiTestCase
from test_student_api import UTC_ISO_FORMAT

URL = "/api/admin/complaints"


class AdminComplaintsTestCase(AdminApiTestCase):
    """Three complaints: self.wifi (Computer Science, assigned to Sara Malik),
    self.mess (Hostel, unassigned) and self.lab (Computer Science, resolved,
    unassigned). self.hostel_staff works in Hostel Management."""

    def setUp(self):
        super().setUp()
        self.hostel = self.department("Hostel Management")
        self.hostel_staff = self.add_user("uid-hostel", "Hina Raza", "Staff", self.hostel)
        hostel_category = next(c for c in self.hostel.categories)
        self.wifi = self.add_complaint(
            self.student_a, "Wi-Fi keeps disconnecting", created_at=datetime(2026, 11, 1, 9))
        self.mess = self.add_complaint(
            self.student_b, "Mess food is cold", category=hostel_category,
            created_at=datetime(2026, 11, 2, 9))
        self.lab = self.add_complaint(
            self.student_b, "100% broken lab_chair",
            category=self.category("Computer Science", "Lab equipment issue"),
            status="Resolved", created_at=datetime(2026, 11, 3, 9))
        assign_complaint(self.wifi.id, self.staff)  # also the newest update
        self.login_as("uid-admin")

    def ids(self, **filters):
        response = self.client.get(URL, query_string=filters)
        self.assertEqual(response.status_code, 200, response.get_json())
        return [c["id"] for c in response.get_json()["complaints"]]

    def assign(self, complaint_id, staff_id, **extra):
        return self.client.post(
            f"{URL}/{complaint_id}/assignments", json={"staff_id": staff_id, **extra})

    def snapshot(self):
        """Every complaint, assignment and update, to prove nothing changed."""
        db.session.expire_all()
        return [
            [tuple(getattr(row, column.name) for column in model.__table__.columns)
             for row in db.session.scalars(select(model).order_by(model.id))]
            for model in (Complaint, Assignment, ComplaintUpdate)
        ]


class AdminComplaintListTest(AdminComplaintsTestCase):

    def test_complaints_of_all_departments_newest_first(self):
        data = self.client.get(URL).get_json()
        self.assertEqual([c["id"] for c in data["complaints"]],
                         [self.lab.id, self.mess.id, self.wifi.id])
        self.assertEqual(data["total"], 3)
        wifi = data["complaints"][2]
        self.assertRegex(wifi.pop("updated_at"), UTC_ISO_FORMAT)
        self.assertEqual(wifi, {
            "id": self.wifi.id, "title": "Wi-Fi keeps disconnecting",
            "student_name": "Ayesha Khan", "department": "Computer Science",
            "category": "Software or internet issue", "status": "Open",
            "assigned_to": "Sara Malik", "created_at": "2026-11-01T09:00:00Z",
        })
        self.assertIsNone(data["complaints"][1]["assigned_to"])

    def test_search(self):
        cases = {
            f"#{self.mess.id}": [self.mess.id],
            str(self.mess.id): [self.mess.id],
            "WI-FI": [self.wifi.id],
            "bilal": [self.lab.id, self.mess.id],
            "uid-student-a@": [self.wifi.id],
            "  cold ": [self.mess.id],
            # % and _ are ordinary characters, not wildcards.
            "100%": [self.lab.id],
            "lab_chair": [self.lab.id],
            "_": [self.lab.id],
            "nothing like this": [],
            "#": [], "#abc": [], "#99999999999999": [],
            "' OR 1=1 --": [],
            "co\x00ld": [self.mess.id],
        }
        for text, expected in cases.items():
            with self.subTest(q=text):
                self.assertEqual(self.ids(q=text), expected)

    def test_each_filter(self):
        self.assertEqual(self.ids(department=self.hostel.id), [self.mess.id])
        self.assertEqual(self.ids(category=self.lab.category_id), [self.lab.id])
        self.assertEqual(self.ids(status="Resolved"), [self.lab.id])
        self.assertEqual(self.ids(status="Made up"), [])
        self.assertEqual(self.ids(assigned="yes"), [self.wifi.id])
        self.assertEqual(self.ids(assigned="no"), [self.lab.id, self.mess.id])
        self.assertEqual(self.ids(q="", department="", sort=""),
                         [self.lab.id, self.mess.id, self.wifi.id])

    def test_search_and_filters_work_together(self):
        self.assertEqual(self.ids(q="bilal", department=self.cs.id, assigned="no",
                                  status="Resolved"), [self.lab.id])
        self.assertEqual(self.ids(q="bilal", department=self.cs.id, status="Open"), [])

    def test_sorting(self):
        self.assertEqual(self.ids(sort="oldest"), [self.wifi.id, self.mess.id, self.lab.id])
        self.assertEqual(self.ids(sort="updated"), [self.wifi.id, self.lab.id, self.mess.id])

    def test_invalid_filters_are_400(self):
        for filters in ({"department": "abc"}, {"category": "-1"}, {"assigned": "maybe"},
                        {"sort": "id; DROP TABLE users"}, {"department": "99999999999"}):
            with self.subTest(filters=filters):
                response = self.client.get(URL, query_string=filters)
                self.assertEqual(response.status_code, 400)
                self.assertIn("not valid", response.get_json()["error"])

    def test_a_reassigned_complaint_is_listed_once(self):
        assign_complaint(self.wifi.id, self.other_staff)
        self.assertEqual(self.ids(), [self.lab.id, self.mess.id, self.wifi.id])
        self.assertEqual(self.ids(assigned="yes"), [self.wifi.id])

    def test_options(self):
        data = self.client.get("/api/admin/complaint-options").get_json()
        self.assertEqual(len(data["departments"]), 5)
        self.assertEqual(len(data["categories"]), 21)
        self.assertEqual(data["categories"][-1]["name"], "Other")
        self.assertEqual(data["statuses"], ["Open", "In Progress", "Resolved", "Closed"])


class AdminNoComplaintsTest(AdminApiTestCase):

    def test_empty_list_and_dashboard(self):
        self.login_as("uid-admin")
        self.assertEqual(self.client.get(URL).get_json(), {"complaints": [], "total": 0})
        self.assertEqual(self.client.get("/api/admin/dashboard").get_json(), {
            "total": 0, "unassigned": 0, "staff": 2, "latest": [],
            "by_status": {"Open": 0, "In Progress": 0, "Resolved": 0, "Closed": 0},
        })


class AdminDashboardTest(AdminComplaintsTestCase):

    def test_numbers(self):
        data = self.client.get("/api/admin/dashboard").get_json()
        self.assertEqual((data["total"], data["unassigned"], data["staff"]), (3, 2, 3))
        self.assertEqual(data["by_status"],
                         {"Open": 2, "In Progress": 0, "Resolved": 1, "Closed": 0})
        self.assertEqual([c["id"] for c in data["latest"]],
                         [self.lab.id, self.mess.id, self.wifi.id])

    def test_only_five_complaints_are_listed(self):
        for _ in range(4):
            self.add_complaint(self.student_a)
        data = self.client.get("/api/admin/dashboard").get_json()
        self.assertEqual((data["total"], len(data["latest"])), (7, 5))


class AdminComplaintDetailTest(AdminComplaintsTestCase):

    def get(self, complaint_id):
        return self.client.get(f"{URL}/{complaint_id}")

    def test_details(self):
        data = self.get(self.wifi.id).get_json()["complaint"]
        self.assertEqual(data["title"], "Wi-Fi keeps disconnecting")
        self.assertEqual(data["description"], self.wifi.description)
        self.assertEqual(data["student"],
                         {"full_name": "Ayesha Khan", "email": "uid-student-a@uni.test"})
        self.assertEqual((data["department"], data["category"], data["status"]),
                         ("Computer Science", "Software or internet issue", "Open"))
        self.assertEqual(data["assigned_to"],
                         {"id": self.staff.id, "full_name": "Sara Malik"})
        self.assertEqual(data["created_at"], "2026-11-01T09:00:00Z")

    def test_firebase_uids_are_never_sent(self):
        for url in (f"{URL}/{self.wifi.id}", "/api/admin/staff",
                    f"/api/admin/staff/{self.staff.id}"):
            self.assertNotIn("firebase", self.client.get(url).get_data(as_text=True).lower())

    def test_both_histories_are_complete_and_oldest_first(self):
        assign_complaint(self.wifi.id, self.other_staff, assigned_by=self.admin)
        # Saved in the "wrong" order on purpose.
        for hour, note in ((12, "Second"), (10, "First")):
            db.session.add(ComplaintUpdate(
                complaint=self.wifi, author=self.staff, note=note,
                created_at=datetime(2026, 11, 1, hour)))
        db.session.commit()

        data = self.get(self.wifi.id).get_json()["complaint"]
        self.assertEqual([u["note"] for u in data["updates"]], ["First", "Second"])
        self.assertEqual(data["updates"][0]["author_name"], "Sara Malik")
        first, second = data["assignments"]
        self.assertEqual((first["staff_name"], first["assigned_by"]), ("Sara Malik", None))
        self.assertRegex(first["unassigned_at"], UTC_ISO_FORMAT)
        self.assertEqual((second["staff_name"], second["assigned_by"], second["unassigned_at"]),
                         ("Usman Tariq", "Admin User", None))

    def test_missing_complaint_is_404(self):
        for complaint_id in (999, 99999999999999):
            self.assertEqual(self.get(complaint_id).status_code, 404)

    def test_only_staff_who_can_log_in_are_offered(self):
        data = self.get(self.wifi.id).get_json()["complaint"]
        self.assertEqual(data["eligible_staff"], [
            {"id": self.staff.id, "full_name": "Sara Malik", "active_complaints": 1},
            {"id": self.other_staff.id, "full_name": "Usman Tariq", "active_complaints": 0},
        ])
        self.inactive = {"uid-staff-2"}
        data = self.get(self.wifi.id).get_json()["complaint"]
        self.assertEqual([s["full_name"] for s in data["eligible_staff"]], ["Sara Malik"])

    def test_closed_complaint_cannot_be_assigned(self):
        self.wifi.status = self.status("Closed")
        db.session.commit()
        data = self.get(self.wifi.id).get_json()["complaint"]
        self.assertFalse(data["can_assign"])
        self.assertEqual(data["eligible_staff"], [])


class AdminAssignTest(AdminComplaintsTestCase):

    def history(self, complaint):
        db.session.expire_all()
        return [(a.staff_id, a.assigned_by_id, a.unassigned_at is None)
                for a in complaint.assignments]

    def test_assign_and_record_the_admin(self):
        response = self.assign(self.mess.id, self.hostel_staff.id)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["complaint"]["assigned_to"]["full_name"], "Hina Raza")
        self.assertEqual(self.history(self.mess),
                         [(self.hostel_staff.id, self.admin.id, True)])

    def test_reassign_keeps_the_history(self):
        self.assertEqual(self.assign(self.wifi.id, self.other_staff.id).status_code, 201)
        self.assertEqual(self.history(self.wifi), [
            (self.staff.id, None, False), (self.other_staff.id, self.admin.id, True)])

    def test_access_moves_to_the_new_staff_member(self):
        self.assign(self.wifi.id, self.other_staff.id)
        for uid, status_code in (("uid-staff", 404), ("uid-staff-2", 200)):
            self.login_as(uid)
            response = self.client.get(f"/api/staff/complaints/{self.wifi.id}")
            self.assertEqual(response.status_code, status_code, uid)

    def test_assigning_does_not_change_the_status_or_add_an_update(self):
        self.assign(self.mess.id, self.hostel_staff.id,
                    status="Closed", new_status="Closed", note="Hi", title="Changed")
        db.session.expire_all()
        self.assertEqual((self.mess.status.name, self.mess.title), ("Open", "Mess food is cold"))
        self.assertEqual(self.count(ComplaintUpdate), 0)

    def test_refused_assignments_change_nothing(self):
        closed = self.add_complaint(self.student_a, status="Closed")
        before = self.snapshot()
        cases = [
            (self.mess.id, self.staff.id, 400, "works in Computer Science"),
            (self.wifi.id, self.student_b.id, 400, "Staff user"),
            (self.wifi.id, self.admin.id, 400, "Staff user"),
            (self.wifi.id, 99999, 400, "Staff user"),
            (self.wifi.id, self.staff.id, 400, "already assigned to Sara Malik"),
            (closed.id, self.staff.id, 400, "closed"),
            (99999, self.staff.id, 404, "not found"),
            (99999999999999, self.staff.id, 404, "not found"),
        ]
        for value in (None, "", "abc", 0, -1, 1.5, True, [1], {"id": 1}, 99999999999):
            cases.append((self.wifi.id, value, 400, "choose a staff member"))
        for complaint_id, staff_id, status_code, message in cases:
            with self.subTest(complaint=complaint_id, staff=staff_id):
                response = self.assign(complaint_id, staff_id)
                self.assertEqual(response.status_code, status_code)
                self.assertIn(message, response.get_json()["error"])
        self.assertEqual(self.snapshot(), before)

    def test_body_that_is_not_a_json_object(self):
        before = self.snapshot()
        for body in ("", "not json", "[1]", "5", "null"):
            response = self.client.post(f"{URL}/{self.wifi.id}/assignments", data=body,
                                        content_type="application/json")
            self.assertEqual(response.status_code, 400, body)
        self.assertEqual(self.snapshot(), before)

    def test_disabled_or_deleted_account_is_refused(self):
        self.inactive = {"uid-staff-2"}
        before = self.snapshot()
        response = self.assign(self.wifi.id, self.other_staff.id)
        self.assertEqual(response.status_code, 400)
        self.assertIn("disabled or deleted", response.get_json()["error"])
        self.assertEqual(self.snapshot(), before)

    def test_nothing_is_assigned_when_firebase_cannot_be_asked(self):
        self.inactive = None
        before = self.snapshot()
        response = self.assign(self.wifi.id, self.other_staff.id)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.snapshot(), before)

    def test_other_roles_cannot_assign(self):
        before = self.snapshot()
        for uid, status_code in (("uid-student-a", 403), ("uid-staff", 403),
                                 ("uid-nobody", 403), (None, 401)):
            self.login_as(uid)
            response = self.assign(self.wifi.id, self.other_staff.id,
                                   role="Admin", assigned_by=self.admin.id)
            self.assertEqual(response.status_code, status_code)
        self.assertEqual(self.snapshot(), before)


class AdminRestrictionsTest(AdminComplaintsTestCase):
    """What an Admin must NOT be able to do."""

    def test_the_admin_api_has_exactly_these_writing_endpoints(self):
        writing = {
            (method, rule.rule)
            for rule in self.app.url_map.iter_rules()
            if rule.rule.startswith(("/api/admin", "/admin"))
            for method in rule.methods - {"GET", "HEAD", "OPTIONS"}
        }
        self.assertEqual(writing, {
            ("POST", "/api/admin/complaints/<int:complaint_id>/assignments"),
            ("PATCH", "/api/admin/staff/<int:staff_id>"),
            ("POST", "/api/admin/users"),
            ("PATCH", "/api/admin/users/<int:user_id>"),
            ("PUT", "/api/admin/users/<int:user_id>/account"),
            ("POST", "/api/admin/users/<int:user_id>/password-email"),
            ("POST", "/api/admin/departments"),
            ("PATCH", "/api/admin/departments/<int:department_id>"),
            ("POST", "/api/admin/departments/<int:department_id>/categories"),
            ("PATCH", "/api/admin/categories/<int:category_id>"),
        })

    def test_complaints_and_history_cannot_be_changed_or_deleted(self):
        before = self.snapshot()
        complaint = f"{URL}/{self.wifi.id}"
        body = {"status": "Closed", "new_status": "In Progress", "note": "Hi",
                "current_status": "Open", "title": "Changed", "description": "Changed"}
        requests = [(method, complaint) for method in ("PUT", "PATCH", "DELETE", "POST")]
        requests += [
            ("DELETE", complaint + "/assignments"), ("PUT", complaint + "/assignments"),
            ("DELETE", complaint + "/assignments/1"), ("POST", complaint + "/updates"),
            ("DELETE", complaint + "/updates/1"), ("DELETE", f"/api/admin/staff/{self.staff.id}"),
        ]
        for method, url in requests:
            with self.subTest(method=method, url=url):
                response = self.client.open(url, method=method, json=body)
                self.assertIn(response.status_code, (404, 405))
        self.assertEqual(self.snapshot(), before)

    def test_the_staff_and_student_apis_refuse_an_admin(self):
        before = self.snapshot()
        update = {"note": "Hi", "new_status": "In Progress", "current_status": "Open"}
        for url, body in ((f"/api/staff/complaints/{self.wifi.id}/updates", update),
                          ("/api/student/complaints", self.valid_body())):
            self.assertEqual(self.client.post(url, json=body).status_code, 403, url)
        self.assertEqual(self.snapshot(), before)
