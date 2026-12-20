"""
tests/test_admin_users.py

Purpose: Automated tests for the list of users
(app/routes/admin_users.py).

Uses an in-memory SQLite database, never the real PostgreSQL database. The
login and the Firebase account check are simulated (see test_admin_api.py).
Creating users is tested in test_admin_user_creation.py, changing them in
test_admin_user_edit.py and test_admin_user_account.py.
That nobody except an admin can use the list is also checked for every Admin
API request in test_admin_api.py.
"""

from unittest import mock

from app import firebase_auth
from app.models import User
from app.routes import admin_users
from test_admin_api import ADMIN_ONLY, AdminApiTestCase

URL = "/api/admin/users"


class AdminUsersTest(AdminApiTestCase):

    def setUp(self):
        super().setUp()
        self.hostel = self.department("Hostel Management")
        self.add_user("uid-hostel", "Hina Raza", "Staff", self.hostel)
        self.login_as("uid-admin")

    def get(self, **filters):
        response = self.client.get(URL, query_string=filters)
        self.assertEqual(response.status_code, 200, filters)
        return response.get_json()

    def names(self, **filters):
        return [user["full_name"] for user in self.get(**filters)["users"]]

    # --- Who may use it -----------------------------------------------------
    def test_only_admins_can_see_the_users(self):
        for uid, status_code in ((None, 401), ("uid-nobody", 403),
                                 ("uid-student-a", 403), ("uid-staff", 403)):
            with self.subTest(uid=uid):
                self.login_as(uid)
                response = self.client.get(
                    URL, query_string={"role": "Admin"}, headers={"X-Role": "Admin"})
                self.assertEqual(response.status_code, status_code)
                self.assertNotIn("@uni.test", response.get_data(as_text=True))
        self.assertEqual(response.get_json(), ADMIN_ONLY)

    def test_users_cannot_be_deleted_or_changed_all_at_once(self):
        before = self.get()
        user = f"{URL}/{self.student_a.id}"
        for method, url in (("PUT", URL), ("PATCH", URL), ("DELETE", URL),
                            ("PUT", user), ("DELETE", user), ("POST", user)):
            with self.subTest(method=method, url=url):
                response = self.client.open(url, method=method, json={
                    "full_name": "New", "email": "new@uni.test", "role": "Admin"})
                self.assertEqual(response.status_code, 405)
        self.assertEqual(self.get(), before)

    # --- The list -----------------------------------------------------------
    def test_every_user_is_listed_by_name(self):
        data = self.get()
        self.assertEqual(data["total"], self.count(User))
        self.assertEqual(len(data["users"]), data["total"])
        self.assertEqual(self.names(), sorted(self.names()))
        users = {user["full_name"]: user for user in data["users"]}
        self.assertEqual(
            {name: (users[name]["email"], users[name]["role"],
                    users[name]["department"], users[name]["account"])
             for name in ("Ayesha Khan", "Hina Raza", "Admin User")},
            {"Ayesha Khan": ("uid-student-a@uni.test", "Student", None, "Active"),
             "Hina Raza": ("uid-hostel@uni.test", "Staff", "Hostel Management", "Active"),
             "Admin User": ("uid-admin@uni.test", "Admin", None, "Active")})

    def test_only_these_fields_are_sent(self):
        response = self.client.get(URL)
        self.assertEqual(set(response.get_json()["users"][0]), {
            "id", "full_name", "email", "role", "department", "account", "created_at"})
        self.assertNotIn("firebase_uid", response.get_data(as_text=True))
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    # --- Search -------------------------------------------------------------
    def test_search_by_name_and_email(self):
        for text in ("Hina", "hINA rAZA", "  raza ", "uid-hostel", "HOSTEL@UNI"):
            with self.subTest(text=text):
                self.assertEqual(self.names(q=text), ["Hina Raza"])
        self.assertEqual(self.names(q="nobody-like-this"), [])
        self.assertEqual(self.get(q="hina")["total"], self.count(User))  # before filtering

    def test_search_treats_special_characters_as_text(self):
        for text in ("%", "_", "\\", "' OR 1=1 --"):
            with self.subTest(text=text):
                self.assertEqual(self.names(q=text), [])
        self.assertEqual(self.names(q="Hi\x00na"), ["Hina Raza"])

    # --- Filters ------------------------------------------------------------
    def test_role_filter(self):
        found = 0
        for role in ("Student", "Staff", "Admin"):
            users = self.get(role=role)["users"]
            self.assertEqual({user["role"] for user in users}, {role})
            found += len(users)
        self.assertEqual(found, self.count(User))

    def test_department_filter(self):
        self.assertEqual(self.names(department=self.hostel.id), ["Hina Raza"])
        self.assertEqual(self.names(department=self.cs.id), ["Sara Malik", "Usman Tariq"])
        self.assertEqual(self.names(department=999), [])

    def test_search_and_filters_work_together(self):
        self.assertEqual(self.names(q="sara", role="Staff", department=self.cs.id), ["Sara Malik"])
        self.assertEqual(self.names(q="sara", department=self.hostel.id), [])
        self.assertEqual(self.names(role="Student", department=self.cs.id), [])

    def test_empty_filters_are_ignored(self):
        self.assertEqual(len(self.names(q=" ", role="", department="")), self.count(User))

    def test_invalid_filters_are_400(self):
        for filters in ({"role": "Owner"}, {"role": "admin"}, {"department": "abc"},
                        {"department": "0"}, {"department": "-1"}, {"department": "9" * 20}):
            with self.subTest(filters=filters):
                response = self.client.get(URL, query_string=filters)
                self.assertEqual(response.status_code, 400)
                self.assertIn("filter is not valid", response.get_json()["error"])

    # --- Account status -----------------------------------------------------
    def test_inactive_accounts(self):
        self.inactive = {"uid-hostel", "uid-student-a"}
        accounts = {user["full_name"]: user["account"] for user in self.get()["users"]}
        self.assertEqual({name for name, account in accounts.items() if account == "Inactive"},
                         {"Hina Raza", "Ayesha Khan"})
        self.assertEqual(set(accounts.values()), {"Active", "Inactive"})

    def test_list_still_works_when_firebase_cannot_be_asked(self):
        self.inactive = None
        users = self.get()["users"]
        self.assertEqual(len(users), self.count(User))
        self.assertEqual({user["account"] for user in users}, {"Unknown"})

    def test_only_the_shown_users_are_looked_up_and_nothing_is_changed(self):
        """The real helper, with only the Firebase SDK mocked."""
        self.app.extensions["firebase_admin"] = object()
        record = mock.Mock(uid="uid-hostel", disabled=True)
        with mock.patch.object(admin_users, "inactive_firebase_uids",
                               firebase_auth.inactive_firebase_uids), \
                mock.patch.object(firebase_auth, "auth") as sdk:
            sdk.UidIdentifier.side_effect = lambda uid: uid
            sdk.get_users.return_value = mock.Mock(users=[record])
            (user,) = self.get(q="hina")["users"]
        self.assertEqual(user["account"], "Inactive")
        self.assertEqual(sdk.get_users.call_args.args[0], ["uid-hostel"])
        self.assertEqual({call[0] for call in sdk.method_calls}, {"UidIdentifier", "get_users"})
