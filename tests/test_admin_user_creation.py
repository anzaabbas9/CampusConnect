"""
tests/test_admin_user_creation.py

Purpose: Automated tests for creating users (app/user_accounts.py and
POST /api/admin/users in app/routes/admin_users.py) and for the command
check-users.

Nothing real is used: the database is an in-memory SQLite database, the login
is simulated (see test_admin_api.py), and FakeFirebase below replaces the
Firebase functions. No real account is created and no e-mail is sent.
"""

import json
import re
from unittest import mock

from firebase_admin import auth
from firebase_admin.exceptions import InvalidArgumentError, UnavailableError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError

from app import user_accounts
from app.extensions import db
from app.models import User
from test_admin_api import ADMIN_ONLY, AdminApiTestCase

URL = "/api/admin/users"


class FakeFirebase:
    """Firebase accounts in a dictionary {uid: e-mail}."""

    def __init__(self, accounts):
        self.accounts = dict(accounts)
        self.created_with = []
        self.deleted = []

    def get_user_by_email(self, email, app):
        for uid, known_email in self.accounts.items():
            if known_email == email:
                return mock.Mock(uid=uid)
        raise auth.UserNotFoundError("no such user")

    def create_user(self, app, **values):
        self.created_with.append(values)
        if values["email"] in self.accounts.values():
            raise auth.EmailAlreadyExistsError("exists", None, None)
        self.accounts[values["uid"]] = values["email"]
        return mock.Mock(uid=values["uid"])

    def delete_user(self, uid, app):
        self.deleted.append(uid)
        if uid not in self.accounts:
            raise auth.UserNotFoundError("no such user")
        del self.accounts[uid]


class UserCreationTestCase(AdminApiTestCase):

    def setUp(self):
        super().setUp()
        users = db.session.scalars(select(User)).all()
        self.firebase = FakeFirebase({user.firebase_uid: user.email for user in users})
        self.app.extensions["firebase_admin"] = mock.Mock(project_id="test-project")
        for name in ("get_user_by_email", "create_user", "delete_user"):
            self.patch(auth, name, side_effect=getattr(self.firebase, name))
        self.session = self.patch(user_accounts, "AuthorizedSession").return_value
        self.session.__enter__.return_value = self.session
        self.session.post.return_value = mock.Mock(status_code=200)
        self.before = (self.count(User), dict(self.firebase.accounts))
        self.login_as("uid-admin")

    def patch(self, target, name, **kwargs):
        patcher = mock.patch.object(target, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def body(self, **changes):
        return {"full_name": "Zara Ali", "email": "zara@uni.test", "role": "Student", **changes}

    def staff_body(self, **changes):
        return self.body(role="Staff", department_id=self.cs.id, **changes)

    def create(self, body):
        return self.client.post(URL, json=body)

    def user(self, email="zara@uni.test"):
        db.session.expire_all()
        return db.session.scalar(select(User).where(User.email == email))

    def assert_nothing_created(self):
        self.assertEqual((self.count(User), self.firebase.accounts), self.before)
        self.session.post.assert_not_called()


class CreateUserTest(UserCreationTestCase):

    def test_create_a_student(self):
        response = self.create(self.body())
        self.assertEqual(response.status_code, 201)
        data = response.get_json()
        self.assertTrue(data["email_sent"])
        self.assertEqual(
            {k: data["user"][k] for k in ("full_name", "email", "role", "department", "account")},
            {"full_name": "Zara Ali", "email": "zara@uni.test", "role": "Student",
             "department": None, "account": "Active"})
        self.assertIsNone(self.user().department_id)

    def test_create_a_staff_member(self):
        response = self.create(self.staff_body())
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["user"]["department"], "Computer Science")
        self.assertEqual((self.user().role, self.user().department), ("Staff", self.cs))

    def test_both_systems_have_the_same_uid_and_email(self):
        for number, body in enumerate((self.body(), self.staff_body(email="omar@uni.test")), 1):
            self.create(body)
            self.assertEqual(self.firebase.accounts[self.user(body["email"]).firebase_uid],
                             body["email"])
            self.assertEqual(self.count(User), self.before[0] + number)
        db.session.expire_all()
        self.assertEqual(
            {user.firebase_uid: user.email for user in db.session.scalars(select(User))},
            self.firebase.accounts)

    def test_name_and_email_are_cleaned(self):
        self.create(self.body(full_name="  Zara   Ali ", email="  Zara@UNI.test "))
        self.assertEqual(self.user().full_name, "Zara Ali")

    def test_the_new_user_can_log_in_with_the_right_role_only(self):
        self.create(self.body())
        self.login_as(self.user().firebase_uid)
        self.assertEqual(self.client.get("/api/student/complaints").status_code, 200)
        self.assertEqual(self.client.get("/api/staff/complaints").status_code, 403)
        self.assertEqual(self.client.get(URL).status_code, 403)

    def test_a_new_staff_member_can_receive_complaints(self):
        self.create(self.staff_body())
        complaint = self.add_complaint(self.student_a)
        response = self.client.post(f"/api/admin/complaints/{complaint.id}/assignments",
                                    json={"staff_id": self.user().id})
        self.assertEqual(response.status_code, 201)


class ValidationTest(UserCreationTestCase):

    def assert_refused(self, body, field):
        with self.subTest(field=field, body=body):
            response = self.create(body)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(list(response.get_json()["errors"]), [field])
            self.assert_nothing_created()

    def test_invalid_names(self):
        for name in (None, "", "   ", "\x00", "123", 5, ["Zara"], "x" * 101):
            self.assert_refused(self.body(full_name=name), "full_name")

    def test_invalid_emails(self):
        for email in (None, "", "  ", 5, "zara", "zara@", "@uni.test", "zara@uni", "a b@uni.test",
                      "zara@uni.test, omar@uni.test", "zara@uni.test\nBcc: x@uni.test",
                      "zara@@uni.test", "z\x00ara@uni.test", "x" * 250 + "@uni.test"):
            self.assert_refused(self.body(email=email), "email")

    def test_only_student_and_staff_can_be_chosen(self):
        for role in ("Admin", "admin", "student", "STAFF", " Staff", "Owner", "", None, 1, ["Staff"]):
            self.assert_refused(self.body(role=role), "role")
            self.assert_refused(self.body(role=role, department_id=self.cs.id), "role")

    def test_staff_need_an_existing_department(self):
        for department_id in (None, "", "abc", 0, -1, 999, True, 10**30):
            self.assert_refused(self.staff_body() | {"department_id": department_id}, "department_id")
        self.assert_refused(self.body(role="Staff"), "department_id")

    def test_students_cannot_have_a_department(self):
        for department_id in (self.cs.id, 999, "abc"):
            self.assert_refused(self.body(department_id=department_id), "department_id")
        self.assertEqual(self.create(self.body(department_id=None)).status_code, 201)

    def test_bodies_that_are_not_an_object(self):
        for body in ("not json", "[]", "null", '"text"'):
            response = self.client.post(URL, data=body, content_type="application/json")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(set(response.get_json()["errors"]), {"full_name", "email", "role"})
        self.assert_nothing_created()

    def test_other_fields_are_ignored(self):
        self.create(self.body(firebase_uid="uid-mine", id=999, password="secret-pass",
                              email_verified=True, custom_claims={"role": "Admin"}))
        self.assertNotIn(self.user().firebase_uid, ("uid-mine", None))
        self.assertNotEqual(self.user().id, 999)
        self.assertEqual(set(self.firebase.created_with[0]), {"uid", "email"})


class DuplicateTest(UserCreationTestCase):

    def test_email_that_exists_in_the_database(self):
        for email in ("uid-student-a@uni.test", " UID-Student-A@uni.test "):
            response = self.create(self.body(email=email))
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.get_json()["errors"], {"email": user_accounts.EMAIL_TAKEN})
        self.assertEqual(self.firebase.created_with, [])
        self.assert_nothing_created()

    def test_email_that_exists_only_in_firebase_is_never_linked(self):
        self.firebase.accounts["uid-stranger"] = "zara@uni.test"
        self.before = (self.before[0], dict(self.firebase.accounts))
        response = self.create(self.body())
        self.assertEqual(response.status_code, 409)
        self.assertIn("Firebase Console", response.get_json()["errors"]["email"])
        self.assertEqual((self.firebase.created_with, self.firebase.deleted), ([], []))
        self.assert_nothing_created()

    def test_same_request_twice(self):
        self.assertEqual(self.create(self.body()).status_code, 201)
        self.assertEqual(self.create(self.body()).status_code, 409)
        self.assertEqual(self.count(User), self.before[0] + 1)
        self.assertEqual(self.firebase.deleted, [])

    def test_somebody_else_uses_the_email_at_the_same_moment(self):
        """Firebase refuses it after our check. The other account must stay."""
        self.firebase.accounts["uid-other"] = "zara@uni.test"
        self.before = (self.before[0], dict(self.firebase.accounts))
        with mock.patch.object(auth, "get_user_by_email", side_effect=auth.UserNotFoundError("x")):
            response = self.create(self.body())
        self.assertEqual(response.status_code, 409)
        self.assert_nothing_created()


class FailureTest(UserCreationTestCase):
    """Nothing may be left in only one of the two systems."""

    def fail_to_save(self, error):
        with mock.patch.object(db.session, "commit", side_effect=error):
            return self.create(self.body())

    def test_database_errors_delete_the_new_login_again(self):
        for error, status_code in (
                (OperationalError("INSERT secret", {}, Exception("password")), 500),
                (IntegrityError("INSERT secret", {}, Exception("duplicate")), 409)):
            with self.subTest(error=type(error).__name__):
                response = self.fail_to_save(error)
                self.assertEqual(response.status_code, status_code)
                self.assertNotIn("secret", response.get_data(as_text=True))
                # Only the login of this request was deleted.
                self.assertEqual(self.firebase.deleted[-1], self.firebase.created_with[-1]["uid"])
                self.assert_nothing_created()
        self.assertEqual(self.create(self.body()).status_code, 201)  # trying again works

    def test_the_admin_is_told_when_the_login_cannot_be_deleted(self):
        with mock.patch.object(auth, "delete_user", side_effect=UnavailableError("x")), \
                self.assertLogs(self.app.logger, "CRITICAL") as logs:
            response = self.fail_to_save(OperationalError("INSERT", {}, Exception("x")))
        self.assertEqual(response.status_code, 500)
        self.assertIn("Firebase Console", response.get_json()["error"])
        self.assertIn(self.firebase.created_with[0]["uid"], logs.output[0])
        self.assertEqual(self.count(User), self.before[0])

    def test_firebase_cannot_be_reached(self):
        for name in ("get_user_by_email", "create_user"):
            with self.subTest(function=name), \
                    mock.patch.object(auth, name, side_effect=UnavailableError("x")):
                self.assertEqual(self.create(self.body()).status_code, 503)
                self.assert_nothing_created()
        self.app.extensions["firebase_admin"] = None
        self.assertEqual(self.create(self.body()).status_code, 503)
        self.assert_nothing_created()

    def test_answer_of_firebase_is_lost_after_it_created_the_login(self):
        def create_and_fail(**values):
            self.firebase.create_user(**values)
            raise UnavailableError("no answer")
        with mock.patch.object(auth, "create_user", side_effect=create_and_fail):
            self.assertEqual(self.create(self.body()).status_code, 503)
        self.assert_nothing_created()

    def test_email_that_firebase_does_not_accept(self):
        for error in (ValueError("Malformed"), InvalidArgumentError("INVALID_EMAIL")):
            for name in ("get_user_by_email", "create_user"):
                with self.subTest(function=name), mock.patch.object(auth, name, side_effect=error):
                    response = self.create(self.body())
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(list(response.get_json()["errors"]), ["email"])
                    self.assert_nothing_created()


class SavedOrNotTest(UserCreationTestCase):
    """An error while saving: was the row saved or not?"""

    LOST = OperationalError("COMMIT secret", {}, Exception("connection lost"))

    def create_with_commit(self, commit):
        with mock.patch.object(db.session, "commit", side_effect=commit):
            return self.create(self.body())

    def saved_but_error(self):
        """PostgreSQL saved the row, but its answer was lost."""
        type(db.session()).commit(db.session())
        raise self.LOST

    def test_login_is_kept_when_the_row_was_saved(self):
        response = self.create_with_commit(self.saved_but_error)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["user"]["email"], "zara@uni.test")
        self.assertEqual(self.firebase.deleted, [])
        self.assertEqual(self.firebase.accounts[self.user().firebase_uid], "zara@uni.test")
        self.assertEqual(self.count(User), self.before[0] + 1)
        self.session.post.assert_called_once()  # the e-mail is sent as usual
        self.assertEqual(self.create(self.body()).status_code, 409)  # no duplicate

    def test_login_is_deleted_when_the_row_was_not_saved(self):
        self.assertEqual(self.create_with_commit(self.LOST).status_code, 500)
        self.assertEqual(self.firebase.deleted, [self.firebase.created_with[0]["uid"]])
        self.assert_nothing_created()

    def test_login_is_kept_when_the_database_cannot_be_asked(self):
        for was_saved in (True, False):
            with self.subTest(was_saved=was_saved):
                real_scalar = db.session.scalar
                broken = []

                def commit():
                    broken.append(True)
                    if was_saved:
                        self.saved_but_error()
                    raise self.LOST

                def scalar(*args, **kwargs):
                    if broken:
                        raise self.LOST
                    return real_scalar(*args, **kwargs)

                before = self.count(User)
                email = f"saved-{was_saved}@uni.test".lower()
                with mock.patch.object(db.session, "scalar", side_effect=scalar), \
                        mock.patch.object(db.session, "commit", side_effect=commit), \
                        self.assertLogs(self.app.logger, "CRITICAL") as logs:
                    response = self.create(self.body(email=email))
                self.assertEqual(response.status_code, 500)
                self.assertEqual(response.get_json()["error"], user_accounts.SAVE_UNKNOWN)
                self.assertEqual(self.firebase.deleted, [])
                self.assertIn(email, self.firebase.accounts.values())
                self.assertIn(self.firebase.created_with[-1]["uid"], logs.output[0])
                self.assertNotIn("secret", logs.output[0] + response.get_data(as_text=True))
                self.assertEqual(self.count(User), before + was_saved)
                self.session.post.assert_not_called()
                # Trying again cannot create a second account.
                self.assertEqual(self.create(self.body(email=email)).status_code, 409)


class PasswordEmailTest(UserCreationTestCase):

    def url(self, user_id):
        return f"{URL}/{user_id}/password-email"

    def test_firebase_sends_the_email_and_no_password_or_link_is_involved(self):
        with self.assertLogs(self.app.logger, "INFO") as logs:
            response = self.create(self.body(password="secret-pass"))
        (url,), options = self.session.post.call_args
        self.assertTrue(url.endswith("/projects/test-project/accounts:sendOobCode"))
        # "returnOobLink" would make Firebase return the secret link to us.
        self.assertEqual(options["json"], {"requestType": "PASSWORD_RESET", "email": "zara@uni.test"})
        self.assertNotIn("password", self.firebase.created_with[0])
        everything = response.get_data(as_text=True) + "".join(logs.output) + json.dumps(options["json"])
        for secret in ("secret-pass", "oobCode", self.user().firebase_uid):
            self.assertNotIn(secret, everything)

    def test_the_account_stays_when_the_email_fails(self):
        for failure in ({"return_value": mock.Mock(status_code=400)}, {"side_effect": OSError("x")}):
            with self.subTest(failure=failure):
                self.session.post.configure_mock(side_effect=None)
                self.session.post.configure_mock(**failure)
                email = f"user{len(self.firebase.accounts)}@uni.test"
                response = self.create(self.body(email=email))
                self.assertEqual(response.status_code, 201)
                self.assertFalse(response.get_json()["email_sent"])
                self.assertIn(self.user(email).firebase_uid, self.firebase.accounts)
                self.assertEqual(self.client.post(self.url(self.user(email).id)).status_code, 503)

    def test_send_the_email_again(self):
        for user in (self.student_a, self.staff):
            response = self.client.post(self.url(user.id), json={"email": "thief@uni.test"})
            self.assertEqual(response.status_code, 200)
            # Always the address in the database, never one from the browser.
            self.assertEqual(self.session.post.call_args.kwargs["json"]["email"], user.email)

    def test_not_for_admins_or_missing_users(self):
        for user_id in (self.admin.id, 999, 99999999999999):
            self.assertEqual(self.client.post(self.url(user_id)).status_code, 404)
        self.session.post.assert_not_called()


class CooldownTest(UserCreationTestCase):
    """One password e-mail per user and minute. The clock is simulated."""

    def setUp(self):
        super().setUp()
        self.clock = self.patch(user_accounts.time, "monotonic", return_value=1000.0)

    def after(self, seconds):
        self.clock.return_value = 1000.0 + seconds

    def send(self, user):
        return self.client.post(f"{URL}/{user.id}/password-email")

    def test_second_request_is_429(self):
        self.assertEqual(self.send(self.staff).status_code, 200)
        response = self.send(self.staff)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "60")
        self.assertEqual(response.get_json()["retry_after"], 60)
        self.assertIn("try again in 60 seconds", response.get_json()["error"])
        self.session.post.assert_called_once()  # Firebase was not asked again

    def test_boundary(self):
        self.send(self.staff)
        for seconds, retry_after in ((0.1, "60"), (1, "59"), (59, "1"), (59.99, "1")):
            self.after(seconds)
            response = self.send(self.staff)
            self.assertEqual((response.status_code, response.headers["Retry-After"]),
                             (429, retry_after), seconds)
        self.assertIn("in 1 second.", response.get_json()["error"])
        self.after(60)  # refused requests did not make the waiting time longer
        self.assertEqual(self.send(self.staff).status_code, 200)
        self.assertEqual(self.send(self.staff).status_code, 429)  # and it starts again

    def test_the_email_after_creating_counts_too(self):
        user_id = self.create(self.body()).get_json()["user"]["id"]
        url = f"{URL}/{user_id}/password-email"
        self.assertEqual(self.client.post(url).status_code, 429)
        self.after(60)
        self.assertEqual(self.client.post(url).status_code, 200)

    def test_every_user_has_an_own_waiting_time(self):
        self.assertEqual(self.send(self.staff).status_code, 200)
        self.assertEqual(self.send(self.student_a).status_code, 200)
        self.assertEqual(self.create(self.body()).get_json()["email_sent"], True)

    def test_no_waiting_after_a_failed_request(self):
        self.session.post.return_value = mock.Mock(status_code=400)
        for _ in range(2):
            self.assertEqual(self.send(self.staff).status_code, 503)
        created = self.create(self.body()).get_json()
        self.assertFalse(created["email_sent"])
        self.session.post.return_value = mock.Mock(status_code=200)
        self.assertEqual(self.client.post(
            f"{URL}/{created['user']['id']}/password-email").status_code, 200)
        self.assertEqual(self.send(self.staff).status_code, 200)

    def test_two_requests_at_the_same_moment(self):
        """The second one arrives while Firebase is still being asked."""
        inner = []

        def slow_firebase(*args, **kwargs):
            if not inner:
                inner.append(None)
                inner[0] = self.send(self.staff).status_code
            return mock.Mock(status_code=200)
        self.session.post.side_effect = slow_firebase
        self.assertEqual(self.send(self.staff).status_code, 200)
        self.assertEqual(inner, [429])
        self.session.post.assert_called_once()

    def test_old_entries_are_removed_from_memory(self):
        self.send(self.staff)
        self.after(61)
        self.send(self.student_a)
        self.assertEqual(list(self.app.extensions[user_accounts.EMAIL_TIMES_KEY]),
                         [self.student_a.firebase_uid])

    def test_the_login_check_comes_first(self):
        self.send(self.staff)
        for uid, status_code in ((None, 401), ("uid-staff", 403)):
            self.login_as(uid)
            self.assertEqual(self.send(self.staff).status_code, status_code)


class AccessTest(UserCreationTestCase):

    def test_only_admins_can_create_users(self):
        for uid, status_code in ((None, 401), ("uid-nobody", 403),
                                 ("uid-student-a", 403), ("uid-staff", 403)):
            for url in (URL, f"{URL}/{self.student_a.id}/password-email"):
                with self.subTest(uid=uid, url=url):
                    self.login_as(uid)
                    response = self.client.post(url, json=self.body(), headers={"X-Role": "Admin"})
                    self.assertEqual(response.status_code, status_code)
        self.assertEqual(response.get_json(), ADMIN_ONLY)
        self.assertEqual(self.firebase.created_with, [])
        self.assert_nothing_created()

    def test_the_form_has_no_password_and_no_admin_role(self):
        html = self.client.get("/admin/users/new").get_data(as_text=True)
        self.assertNotIn('type="password"', html)
        self.assertEqual(re.findall(r'<option value="(\w+)"', html), ["Student", "Staff"])
        self.assertNotIn("Computer Science", html)  # departments come from the database


class CheckUsersCommandTest(UserCreationTestCase):

    def run_command(self, disabled=()):
        """Firebase as check-users sees it: the accounts of FakeFirebase."""
        logins = [mock.Mock(uid=uid, email=email, disabled=uid in disabled)
                  for uid, email in self.firebase.accounts.items()]
        before = self.count(User)
        with mock.patch.object(auth, "list_users") as list_users:
            list_users.return_value.iterate_all.return_value = iter(logins)
            result = self.app.test_cli_runner().invoke(args=["check-users"])
        self.assertEqual(self.count(User), before)
        self.assertEqual((self.firebase.created_with, self.firebase.deleted), ([], []))
        return result.exit_code, result.output

    def test_everything_matches(self):
        exit_code, output = self.run_command()
        self.assertEqual(exit_code, 0)
        self.assertIn("Both systems match.", output)

    def test_user_without_a_firebase_account(self):
        del self.firebase.accounts["uid-staff"]
        exit_code, output = self.run_command()
        self.assertEqual((exit_code, output.count("PROBLEM")), (1, 1))
        self.assertIn("uid-staff@uni.test, Staff) has no Firebase account", output)

    def test_firebase_account_without_a_user(self):
        self.firebase.accounts["uid-left-over"] = "zara@uni.test"
        exit_code, output = self.run_command()
        self.assertEqual((exit_code, output.count("PROBLEM")), (1, 1))
        self.assertIn("uid-left-over (zara@uni.test) has no users row", output)

    def test_different_emails(self):
        self.firebase.accounts["uid-staff"] = "other@uni.test"
        exit_code, output = self.run_command()
        self.assertEqual((exit_code, output.count("PROBLEM")), (1, 1))
        self.assertIn("another e-mail in Firebase: other@uni.test", output)

    def test_same_email_with_another_uid(self):
        self.firebase.accounts["uid-new"] = self.firebase.accounts.pop("uid-staff")
        exit_code, output = self.run_command()
        self.assertEqual(exit_code, 1)
        self.assertIn("belongs to another Firebase UID", output)

    def test_disabled_accounts_are_only_a_note(self):
        exit_code, output = self.run_command(disabled={"uid-staff"})
        self.assertEqual(exit_code, 0)
        self.assertIn("Note: User", output)

    def test_firebase_cannot_be_asked(self):
        with mock.patch.object(auth, "list_users", side_effect=UnavailableError("secret")):
            result = self.app.test_cli_runner().invoke(args=["check-users"])
        self.assertEqual(result.exit_code, 1)
        self.assertNotIn("secret", result.output)
        self.app.extensions["firebase_admin"] = None
        self.assertIn("not configured", self.app.test_cli_runner().invoke(args=["check-users"]).output)
