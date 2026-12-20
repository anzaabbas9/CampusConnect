"""
tests/test_admin_user_account.py

Purpose: Automated tests for activating and deactivating accounts
(PUT /api/admin/users/<id>/account and set_account_active()).

Nothing real is used: the database is an in-memory SQLite database, the login
is simulated (see test_admin_api.py), and FakeLogins below replaces the
Firebase functions. No real account is changed.
"""

from unittest import mock

from firebase_admin import auth
from firebase_admin.exceptions import UnavailableError
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app import user_accounts
from app.assign import assign_complaint
from app.extensions import db
from app.models import Assignment, Complaint, ComplaintUpdate, User
from app.routes import admin_users
from test_admin_api import ADMIN_ONLY, AdminApiTestCase
from test_student_api import StudentApiTestCase

URL = "/api/admin/users"
DOWN = UnavailableError("secret details")


class FakeLogins:
    """Firebase accounts {uid: e-mail} and the set of disabled uids."""

    def __init__(self, emails, disabled):
        self.emails = dict(emails)
        self.disabled = disabled
        self.updates = []

    def get_user(self, uid, app):
        if uid not in self.emails:
            raise auth.UserNotFoundError("no such user")
        return mock.Mock(uid=uid, email=self.emails[uid], disabled=uid in self.disabled)

    def update_user(self, uid, app, **values):
        self.updates.append((uid, values))
        self.get_user(uid, app)
        if values["disabled"]:
            self.disabled.add(uid)
        else:
            self.disabled.discard(uid)

    def list_users(self, app):
        logins = [self.get_user(uid, app) for uid in self.emails]
        return mock.Mock(iterate_all=lambda: iter(logins))


def patch_firebase(test, disabled):
    """Replace Firebase. Every other writing function of the SDK must stay unused."""
    users = db.session.scalars(select(User)).all()
    fake = FakeLogins({user.firebase_uid: user.email for user in users}, disabled)
    test.app.extensions["firebase_admin"] = object()
    for name in ("get_user", "update_user", "list_users"):
        patcher = mock.patch.object(auth, name, side_effect=getattr(fake, name))
        setattr(test, name, patcher.start())
        test.addCleanup(patcher.stop)
    for name in ("create_user", "delete_user", "delete_users", "set_custom_user_claims"):
        patcher = mock.patch.object(auth, name, side_effect=AssertionError(name))
        patcher.start()
        test.addCleanup(patcher.stop)
    return fake


class AccountTestCase(AdminApiTestCase):

    def setUp(self):
        super().setUp()
        self.firebase = patch_firebase(self, self.inactive)
        self.login_as("uid-admin")

    def put(self, user, **body):
        return self.client.put(f"{URL}/{user.id}/account", json=body)

    def deactivate(self, user):
        return self.put(user, active=False, open_assignments=0)

    def get(self, user):
        return self.client.get(f"{URL}/{user.id}").get_json()["user"]

    def snapshot(self):
        """Every row of every table that could be affected."""
        db.session.expire_all()
        return [
            [tuple(row) for row in db.session.execute(select(model.__table__).order_by(model.id))]
            for model in (User, Complaint, Assignment, ComplaintUpdate)
        ]


class ActivateTest(AccountTestCase):

    def test_deactivate_and_activate_a_student_and_a_staff_member(self):
        before, emails = self.snapshot(), dict(self.firebase.emails)
        for user in (self.student_a, self.staff):
            uid = user.firebase_uid
            for request, account in ((lambda u=user: self.deactivate(u), "Inactive"),
                                     (lambda u=user: self.put(u, active=True), "Active")):
                with self.subTest(uid=uid, account=account):
                    response = request()
                    self.assertEqual(response.status_code, 200)
                    data = response.get_json()
                    self.assertEqual((data["changed"], data["user"]["account"]), (True, account))
            # Only the "disabled" mark of the same account was changed.
            self.assertEqual(self.firebase.updates[-2:],
                             [(uid, {"disabled": True}), (uid, {"disabled": False})])
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.firebase.emails, emails)

    def test_the_status_is_shown_everywhere(self):
        self.deactivate(self.staff)
        self.assertEqual(self.get(self.staff)["account"], "Inactive")
        accounts = {u["id"]: u["account"] for u in self.client.get(URL).get_json()["users"]}
        self.assertEqual(accounts[self.staff.id], "Inactive")
        self.assertEqual(list(accounts.values()).count("Inactive"), 1)

    def test_repeated_requests_change_nothing_more(self):
        self.assertTrue(self.deactivate(self.student_a).get_json()["changed"])
        for _ in range(2):
            response = self.deactivate(self.student_a)
            self.assertEqual(response.status_code, 200)
            data = response.get_json()
            self.assertEqual((data["changed"], data["user"]["account"]), (False, "Inactive"))
        self.assertFalse(self.put(self.student_b, active=True).get_json()["changed"])
        self.assertEqual(len(self.firebase.updates), 1)

    def test_a_student_with_complaints_can_be_deactivated(self):
        assign_complaint(self.add_complaint(self.student_a).id, self.staff, assigned_by=self.admin)
        before = self.snapshot()
        self.assertEqual(self.deactivate(self.student_a).status_code, 200)
        self.assertEqual(self.snapshot(), before)
        self.login_as("uid-staff")  # staff can still work on the complaint
        self.assertEqual(len(self.client.get("/api/staff/complaints").get_json()["complaints"]), 1)

    def test_invalid_bodies(self):
        for body in ({}, {"active": None}, {"active": "false"}, {"active": 0}, {"disabled": True}):
            self.assertEqual(self.put(self.student_a, **body).status_code, 400, body)
        for data in ("not json", "[]", "null"):
            response = self.client.put(f"{URL}/{self.student_a.id}/account", data=data,
                                       content_type="application/json")
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.firebase.updates, [])

    def test_other_fields_are_ignored(self):
        before = self.snapshot()
        self.put(self.student_a, active=False, firebase_uid="uid-student-b", email="x@uni.test",
                 role="Admin", id=self.student_b.id)
        self.assertEqual(self.inactive, {"uid-student-a"})
        self.assertEqual(self.snapshot(), before)


class StaffWarningTest(AccountTestCase):

    def setUp(self):
        super().setUp()
        self.complaints = [self.add_complaint(self.student_a, f"Complaint {n}") for n in range(5)]
        for complaint in self.complaints:
            assign_complaint(complaint.id, self.staff, assigned_by=self.admin)
        assign_complaint(self.complaints[4].id, self.other_staff)  # reassigned: not counted
        for number, status in ((1, "In Progress"), (2, "Resolved"), (3, "Closed")):
            self.complaints[number].status = self.status(status)
        db.session.commit()

    def test_the_count_has_every_assigned_complaint_that_is_not_closed(self):
        for user, count in ((self.staff, 3), (self.other_staff, 1), (self.student_a, 0)):
            self.assertEqual(self.get(user)["open_assignments"], count)

    def test_only_with_the_right_number(self):
        for body in ({}, {"open_assignments": None}, {"open_assignments": 0},
                     {"open_assignments": 2}, {"open_assignments": "3"}):
            response = self.put(self.staff, active=False, **body)
            self.assertEqual(response.status_code, 409, body)
            self.assertEqual(response.get_json()["open_assignments"], 3)
        self.assertEqual(self.firebase.updates, [])
        self.assertEqual(self.put(self.staff, active=False, open_assignments=3).status_code, 200)

    def test_assignments_and_history_stay_and_can_be_reassigned(self):
        before = self.snapshot()
        response = self.put(self.staff, active=False, open_assignments=3)
        self.assertEqual(response.get_json()["user"]["open_assignments"], 3)  # still a warning
        self.assertEqual(self.snapshot(), before)

        url = f"/api/admin/complaints/{self.complaints[0].id}"
        names = [s["full_name"] for s in self.client.get(url).get_json()["complaint"]["eligible_staff"]]
        self.assertEqual(names, ["Usman Tariq"])  # the inactive person is not offered
        for user, status_code in ((self.other_staff, 201), (self.staff, 400)):
            response = self.client.post(url + "/assignments", json={"staff_id": user.id})
            self.assertEqual(response.status_code, status_code)
        self.assertEqual(self.get(self.staff)["open_assignments"], 2)

    def test_activating_needs_no_number(self):
        self.inactive.add("uid-staff")
        self.assertEqual(self.put(self.staff, active=True).status_code, 200)

    def test_check_users_reports_work_that_nobody_can_do(self):
        self.put(self.staff, active=False, open_assignments=3)
        before = self.snapshot()
        result = self.app.test_cli_runner().invoke(args=["check-users"])
        self.assertEqual(result.exit_code, 0)  # a note, not a problem
        self.assertIn("is disabled in Firebase and cannot log in.", result.output)
        self.assertIn("still has 3 assigned complaint(s) that are not closed", result.output)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(len(self.firebase.updates), 1)  # only the deactivation itself


class FailureTest(AccountTestCase):

    def assert_error(self, response, status_code, text):
        self.assertEqual(response.status_code, status_code)
        self.assertEqual(response.get_json()["error"], text)

    def set_disabled(self, disabled):
        self.inactive.clear()
        if disabled:
            self.inactive.add("uid-student-a")

    def test_no_firebase_account(self):
        del self.firebase.emails["uid-student-a"]
        before = self.snapshot()
        for active in (True, False):
            self.assert_error(self.put(self.student_a, active=active), 409, user_accounts.NO_LOGIN)
        self.assertEqual(self.firebase.updates, [])
        self.assertEqual(self.snapshot(), before)  # the users row is kept
        result = self.app.test_cli_runner().invoke(args=["check-users"])
        self.assertEqual(result.exit_code, 1)
        self.assertIn("has no Firebase account with the saved UID", result.output)

    def test_firebase_account_disappears_in_between(self):
        self.update_user.side_effect = auth.UserNotFoundError("gone")
        self.assert_error(self.deactivate(self.student_a), 409, user_accounts.NO_LOGIN)

    def test_firebase_is_not_configured(self):
        self.app.extensions["firebase_admin"] = None
        self.assert_error(self.deactivate(self.student_a), 503, user_accounts.ACCOUNT_NOT_CHANGED)

    def test_firebase_does_not_answer(self):
        self.get_user.side_effect = DOWN
        with self.assertLogs(self.app.logger, "ERROR") as logs:
            self.assert_error(self.deactivate(self.student_a), 503, user_accounts.ACCOUNT_NOT_CHANGED)
        self.update_user.assert_not_called()
        text = "".join(logs.output)
        self.assertIn("UnavailableError", text)
        for private in ("secret", "uid-student-a", "@"):
            self.assertNotIn(private, text)

    def test_activating_or_deactivating_fails(self):
        self.update_user.side_effect = DOWN
        for active in (True, False):
            with self.subTest(active=active):
                self.set_disabled(active)
                self.assert_error(self.put(self.student_a, active=active), 503,
                                  user_accounts.ACCOUNT_NOT_CHANGED)
                self.assertEqual("uid-student-a" in self.inactive, active)  # as before

    def test_change_works_but_the_answer_is_lost(self):
        def lost(uid, app, **values):
            self.firebase.update_user(uid, app, **values)
            raise DOWN
        self.update_user.side_effect = lost
        for active in (True, False):
            with self.subTest(active=active):
                self.set_disabled(active)
                response = self.put(self.student_a, active=active)
                self.assertEqual((response.status_code, response.get_json()["changed"]), (200, True))
                self.assertEqual("uid-student-a" in self.inactive, not active)

    def test_unclear_result_is_not_undone_or_repeated(self):
        self.get_user.side_effect = [mock.Mock(disabled=False), DOWN]
        self.update_user.side_effect = DOWN
        self.assert_error(self.deactivate(self.student_a), 503, user_accounts.ACCOUNT_UNKNOWN)
        self.update_user.assert_called_once()

    def test_database_error_before_the_change(self):
        """All reading happens first, so Firebase is not touched."""
        error = OperationalError("SELECT secret", {}, Exception("connection lost"))
        with mock.patch.object(admin_users, "_user_detail_json", side_effect=error):
            response = self.deactivate(self.student_a)
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret", response.get_data(as_text=True))
        self.get_user.assert_not_called()
        self.assertEqual((self.firebase.updates, self.inactive), ([], set()))

    def test_database_error_after_the_change(self):
        """The answer still says what happened, and nothing is undone."""
        before = self.snapshot()
        error = OperationalError("ROLLBACK", {}, Exception("connection lost"))
        with mock.patch.object(db.session, "rollback", side_effect=error), \
                self.assertLogs(self.app.logger, "WARNING"):
            response = self.deactivate(self.student_a)
        self.assertEqual((response.status_code, response.get_json()["user"]["account"]),
                         (200, "Inactive"))
        self.assertEqual(len(self.firebase.updates), 1)
        self.assertEqual(self.snapshot(), before)

    def test_unknown_status_is_shown(self):
        self.inactive = None
        self.assertEqual(self.get(self.student_a)["account"], "Unknown")


class AccessTest(AccountTestCase):

    def test_only_admins(self):
        for uid, status_code in ((None, 401), ("uid-nobody", 403), ("uid-student-a", 403),
                                 ("uid-staff", 403)):
            self.login_as(uid)
            for active in (True, False):
                response = self.client.put(
                    f"{URL}/{self.student_b.id}/account", headers={"X-Role": "Admin"},
                    json={"active": active, "role": "Admin"})
                self.assertEqual(response.status_code, status_code)
        self.assertEqual(response.get_json(), ADMIN_ONLY)
        self.get_user.assert_not_called()
        self.assertEqual(self.firebase.updates, [])

    def assert_admin_protected(self, admin):
        for active in (True, False):
            response = self.put(admin, active=active, open_assignments=0)
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.get_json(), {"error": "Admin accounts cannot be changed here."})
        self.assertEqual(self.firebase.updates, [])

    def test_the_last_active_admin_cannot_be_deactivated(self):
        self.assert_admin_protected(self.admin)  # the only admin, by themselves

    def test_another_admin_cannot_be_deactivated(self):
        other = self.add_user("uid-admin-2", "Other Admin", "Admin")
        db.session.commit()
        self.firebase.emails["uid-admin-2"] = other.email
        self.assert_admin_protected(other)

    def test_missing_users(self):
        for user_id in (0, 999, 99999999999999):
            response = self.client.put(f"{URL}/{user_id}/account", json={"active": False})
            self.assertEqual(response.status_code, 404)


class LoginTest(StudentApiTestCase):
    """The real login check of every module. Only the Firebase SDK is simulated:
    here the token is simply the uid."""

    def setUp(self):
        super().setUp()
        self.inactive = set()
        self.firebase = patch_firebase(self, self.inactive)

        def verify(token, app, check_revoked, clock_skew_seconds):
            self.assertTrue(check_revoked)  # otherwise "disabled" is not checked
            if token in self.inactive:
                raise auth.UserDisabledError("disabled")
            return {"uid": token}

        def get_users(identifiers, app):
            return mock.Mock(users=[self.firebase.get_user(i.uid, app) for i in identifiers])
        for name, function in (("verify_id_token", verify), ("get_users", get_users)):
            patcher = mock.patch.object(auth, name, side_effect=function)
            patcher.start()
            self.addCleanup(patcher.stop)

    def get(self, url, uid):
        return self.client.get(url, headers={"Authorization": "Bearer " + uid}).status_code

    def set_active(self, user, active):
        response = self.client.put(
            f"{URL}/{user.id}/account", headers={"Authorization": "Bearer uid-admin"},
            json={"active": active, "open_assignments": 0})
        self.assertEqual(response.status_code, 200)

    def test_deactivating_ends_the_login_at_once_and_activating_allows_it(self):
        for user, uid, url in ((self.student_a, "uid-student-a", "/api/student/complaints"),
                               (self.staff, "uid-staff", "/api/staff/complaints")):
            with self.subTest(uid=uid):
                self.assertEqual(self.get(url, uid), 200)
                self.set_active(user, False)
                self.assertEqual((self.get(url, uid), self.get("/api/me", uid)), (401, 401))
                self.set_active(user, True)
                self.assertEqual((self.get(url, uid), self.get("/api/me", uid)), (200, 200))
        self.assertEqual(self.get("/api/staff/complaints", "uid-staff-2"), 200)  # nobody else
