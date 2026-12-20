"""
app/user_accounts.py

Purpose: Creates a CampusConnect account, and activates or deactivates it. An
account has two parts that must always exist together:

    Firebase Authentication   the login (e-mail, and a password that only the
                              user and Firebase know)
    PostgreSQL, table users   name, e-mail, role, department and the Firebase
                              UID of the login

The Admin Module uses it (app/routes/admin_users.py). This
command compares both systems. It only reads, and never changes an account:

    flask --app run.py check-users

PASSWORDS
---------
CampusConnect never creates, sees, stores or logs a password. The Firebase
account is created WITHOUT one. Then Firebase is asked to send its own
"set your password" e-mail. The secret link in it goes from Firebase directly
to the user, never through this server.

IF SOMETHING FAILS HALFWAY
--------------------------
Firebase and PostgreSQL cannot share one transaction. So when the users row
was not saved, the Firebase account that was made a moment ago in the SAME
request is deleted again. No other Firebase account is ever deleted: the UID is
a new random one, made up for this request only.

An error while saving does not prove that nothing was saved: the connection can
break just after PostgreSQL has saved the row. So the row is looked up first.
If it exists, or if the database cannot be asked, the login is kept.
"""

import math
import threading
import time
import uuid

import click
from firebase_admin import auth
from firebase_admin.exceptions import InvalidArgumentError
from flask import current_app
from flask.cli import with_appcontext
from google.auth.transport.requests import AuthorizedSession
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.assign import count_open_assignments
from app.extensions import db
from app.firebase_auth import EXTENSION_KEY
from app.models import User

EMAIL_REQUEST_TIMEOUT_SECONDS = 15

# The password e-mail for one user can be requested once in this time.
PASSWORD_EMAIL_COOLDOWN_SECONDS = 60
# app.extensions[...] = {firebase_uid: time of the last request}. This is only
# kept in memory, so it starts empty when the server starts.
EMAIL_TIMES_KEY = "password_email_times"
_email_times_lock = threading.Lock()

EMAIL_TAKEN = "A user with this e-mail already exists."
EMAIL_TAKEN_IN_FIREBASE = (
    "This e-mail already has a login in Firebase, but no CampusConnect account. "
    "Please check it in the Firebase Console."
)
EMAIL_NOT_VALID = "Please enter a valid e-mail address."
FIREBASE_UNAVAILABLE = (
    "Firebase did not answer, so the account was not created. Please try again later."
)
NO_LOGIN = (
    "This user has no Firebase account, so there is nothing to activate or deactivate. "
    "Please run check-users."
)
ACCOUNT_NOT_CHANGED = "Firebase did not answer, so nothing was changed. Please try again later."
ACCOUNT_UNKNOWN = (
    "Firebase did not answer, so it is not known whether the account was changed. "
    "Please reload the page to see its state."
)
SAVE_UNKNOWN = (
    "The database did not answer, so it is not known whether the account was saved. "
    "Please look for it in the list of users before you try again."
)


class AccountError(Exception):
    """The account was not created. The message is safe to show.

    status: the HTTP status. field: the form field with the problem, if any.
    """

    def __init__(self, message, status, field=None):
        super().__init__(message)
        self.status = status
        self.field = field


class PasswordEmailTooSoon(Exception):
    """An e-mail for this user was requested a moment ago."""

    def __init__(self, seconds):
        super().__init__(
            "An e-mail was requested for this user a moment ago. Please check the "
            f"mailbox, or try again in {seconds} second{'' if seconds == 1 else 's'}."
        )
        self.seconds = seconds


def create_account(full_name, email, role, department_id):
    """Create the Firebase login and the users row, and return the User.

    The values must already be checked (see admin_users.py). Raises
    AccountError if the account cannot be created.
    """
    firebase_app = current_app.extensions.get(EXTENSION_KEY)
    if firebase_app is None:
        raise AccountError(FIREBASE_UNAVAILABLE, 503)
    _check_email_is_free(email, firebase_app)

    uid = uuid.uuid4().hex
    try:
        login = auth.create_user(uid=uid, email=email, app=firebase_app)  # no password
    except Exception as error:
        # Firebase may have created the login although its answer was an error.
        raise _not_created(error, uid, firebase_app) from error

    try:
        user = User(
            firebase_uid=login.uid,
            full_name=full_name,
            email=email,
            role=role,
            department_id=department_id,
        )
        db.session.add(user)
        db.session.commit()
        return user
    except Exception as error:
        saved_user = _find_saved_user(login.uid, error)
        if saved_user is None:
            raise _not_created(error, uid, firebase_app) from error
        current_app.logger.warning(
            "User %s was saved, although saving ended with an error (%s).",
            saved_user.id, type(error).__name__
        )
        return saved_user


def _find_saved_user(uid, error):
    """After an error while saving: the User with this UID, or None if it was
    not saved. Raises AccountError if the database cannot be asked."""
    try:
        db.session.rollback()
        return db.session.scalar(select(User).where(User.firebase_uid == uid))
    except Exception as check_error:
        current_app.logger.critical(
            "Not known whether the user with the Firebase UID %s was saved (%s, %s). "
            "The login was kept. Please run check-users.",
            uid, type(error).__name__, type(check_error).__name__
        )
        raise AccountError(SAVE_UNKNOWN, 500) from error


def _not_created(error, uid, firebase_app):
    """Remove the login of this request and return the AccountError to raise."""
    # Only the error TYPE is logged: the message can contain the e-mail.
    current_app.logger.error("Account not created (%s).", type(error).__name__)
    removed = _delete_unfinished_login(uid, firebase_app)
    return _account_error(error, removed)


def _check_email_is_free(email, firebase_app):
    """Refuse an e-mail that is already used in PostgreSQL or in Firebase.

    An existing Firebase account is never linked to a new user: we cannot know
    who created it.
    """
    if db.session.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise AccountError(EMAIL_TAKEN, 409, "email")
    try:
        auth.get_user_by_email(email, app=firebase_app)
    except auth.UserNotFoundError:
        return  # free
    except (ValueError, InvalidArgumentError) as error:
        raise AccountError(EMAIL_NOT_VALID, 400, "email") from error
    except Exception as error:
        current_app.logger.error(
            "Could not check an e-mail in Firebase (%s).", type(error).__name__
        )
        raise AccountError(FIREBASE_UNAVAILABLE, 503) from error
    raise AccountError(EMAIL_TAKEN_IN_FIREBASE, 409, "email")


def _delete_unfinished_login(uid, firebase_app):
    """Delete the login of THIS request. Returns False if it may still exist."""
    try:
        auth.delete_user(uid, app=firebase_app)
    except auth.UserNotFoundError:
        pass  # it was never created
    except Exception as error:  # noqa: BLE001 - the admin is told below
        current_app.logger.critical(
            "The Firebase account %s may exist without a users row (%s). "
            "Please delete it in the Firebase Console.", uid, type(error).__name__
        )
        return False
    return True


def _account_error(error, removed):
    """Turn what went wrong into a message for the admin."""
    if isinstance(error, (auth.EmailAlreadyExistsError, IntegrityError)):
        # Somebody else created the same user a moment ago.
        result = AccountError(
            "This account could not be created, because the e-mail was just used "
            "for another account. Please check the list of users.", 409, "email")
    elif isinstance(error, (ValueError, InvalidArgumentError)):
        result = AccountError(EMAIL_NOT_VALID, 400, "email")
    elif isinstance(error, SQLAlchemyError):
        result = AccountError(
            "Sorry, the account could not be saved. Please try again later.", 500)
    else:
        result = AccountError(FIREBASE_UNAVAILABLE, 503)
    if removed:
        return result
    return AccountError(
        f"{result} An unfinished login may be left in Firebase. Please delete this "
        "e-mail in the Firebase Console before you try again.", result.status)


def _reserve_password_email(uid):
    """Note that an e-mail is requested now. Raises PasswordEmailTooSoon if the
    last request was too recent. The lock lets only one of two requests that
    arrive at the same moment pass."""
    with _email_times_lock:
        times = current_app.extensions.setdefault(EMAIL_TIMES_KEY, {})
        now = time.monotonic()
        for old_uid in [u for u, t in times.items()
                        if now - t >= PASSWORD_EMAIL_COOLDOWN_SECONDS]:
            del times[old_uid]  # waited long enough
        if uid in times:
            waiting = PASSWORD_EMAIL_COOLDOWN_SECONDS - (now - times[uid])
            raise PasswordEmailTooSoon(math.ceil(waiting))
        times[uid] = now


def send_password_email(user):
    """Like _request_password_email(), but at most once per minute for each
    user: raises PasswordEmailTooSoon before Firebase is asked.

    If the request fails, the admin does not have to wait.
    """
    uid = user.firebase_uid
    _reserve_password_email(uid)
    accepted = _request_password_email(user.email)
    if not accepted:
        with _email_times_lock:
            current_app.extensions[EMAIL_TIMES_KEY].pop(uid, None)
    return accepted


def _request_password_email(email):
    """Ask Firebase to e-mail a link for choosing a password.

    Returns True if Firebase accepted the request. That does not prove that
    the e-mail has arrived. The link itself is never returned to this server
    (the SDK function generate_password_reset_link() would return it).
    """
    firebase_app = current_app.extensions.get(EXTENSION_KEY)
    if firebase_app is None:
        return False
    try:
        with AuthorizedSession(firebase_app.credential.get_credential()) as session:
            response = session.post(
                "https://identitytoolkit.googleapis.com/v1/projects/"
                f"{firebase_app.project_id}/accounts:sendOobCode",
                json={"requestType": "PASSWORD_RESET", "email": email},
                timeout=EMAIL_REQUEST_TIMEOUT_SECONDS,
            )
    except Exception as error:  # noqa: BLE001 - the account itself is fine
        current_app.logger.error(
            "The password e-mail could not be requested (%s).", type(error).__name__
        )
        return False
    if response.status_code != 200:
        current_app.logger.error(
            "Firebase refused to send a password e-mail (HTTP %s).", response.status_code
        )
        return False
    return True


# ---------------------------------------------------------------------------
# Activate and deactivate
# ---------------------------------------------------------------------------
def set_account_active(user, active):
    """Switch a login on or off in Firebase. Only the "disabled" mark changes:
    nothing is deleted, and the UID, e-mail and password stay the same.

    A deactivated user is refused at once, also if still logged in, because
    verify_bearer_token() asks Firebase in every request.

    Returns True, or False if the account already was like that. Raises
    AccountError if it could not be changed. An unclear result is never undone
    or repeated: Firebase is asked what the state is now.
    """
    firebase_app = current_app.extensions.get(EXTENSION_KEY)
    if firebase_app is None:
        raise AccountError(ACCOUNT_NOT_CHANGED, 503)
    uid = user.firebase_uid
    try:
        if _is_active(uid, firebase_app) == active:
            return False
    except auth.UserNotFoundError as error:
        raise AccountError(NO_LOGIN, 409) from error
    except Exception as error:
        _log_account_error("read", error)
        raise AccountError(ACCOUNT_NOT_CHANGED, 503) from error

    try:
        auth.update_user(uid, disabled=not active, app=firebase_app)
        return True
    except auth.UserNotFoundError as error:
        raise AccountError(NO_LOGIN, 409) from error
    except Exception as error:
        _log_account_error("changed", error)
        # Firebase may have done it although its answer was an error.
        try:
            done = _is_active(uid, firebase_app) == active
        except Exception as check_error:
            _log_account_error("checked", check_error)
            raise AccountError(ACCOUNT_UNKNOWN, 503) from error
        if not done:
            raise AccountError(ACCOUNT_NOT_CHANGED, 503) from error
        return True


def _is_active(uid, firebase_app):
    return not auth.get_user(uid, app=firebase_app).disabled


def _log_account_error(what, error):
    """Only the error TYPE is logged: the message can contain private data."""
    current_app.logger.error(
        "A Firebase account could not be %s (%s).", what, type(error).__name__
    )


# ---------------------------------------------------------------------------
# Command: compare PostgreSQL and Firebase (read-only)
# ---------------------------------------------------------------------------
def compare_accounts(users, logins, open_assignments=None):
    """Compare User rows with Firebase accounts.

    open_assignments: {user id: number of complaints that are not closed and
    assigned to this person}, to find work that nobody can do.

    Returns (problems, notes), two lists of sentences. A disabled login is
    only a note: an account is switched off on purpose.
    """
    problems, notes = [], []
    login_by_uid = {login.uid: login for login in logins}
    login_by_email = {(login.email or "").lower(): login for login in logins}

    for user in users:
        who = f"User {user.id} ({user.email}, {user.role})"
        login = login_by_uid.pop(user.firebase_uid, None)
        if login is None:
            problems.append(f"{who} has no Firebase account with the saved UID.")
            if user.email.lower() in login_by_email:
                problems.append(f"{who}: this e-mail belongs to another Firebase UID.")
            continue
        if (login.email or "").lower() != user.email.lower():
            problems.append(f"{who} has another e-mail in Firebase: {login.email}.")
        if login.disabled:
            notes.append(f"{who} is disabled in Firebase and cannot log in.")
            count = (open_assignments or {}).get(user.id)
            if count:
                notes.append(f"{who} still has {count} assigned complaint(s) that are not "
                             "closed. An admin should reassign them.")
    for login in login_by_uid.values():
        problems.append(f"Firebase account {login.uid} ({login.email}) has no users row.")
    return problems, notes


@click.command("check-users")
@with_appcontext
def check_users_command():
    """Compare the users table with Firebase. Changes nothing.

    Ends with exit code 1 if there is a problem.
    """
    firebase_app = current_app.extensions.get(EXTENSION_KEY)
    if firebase_app is None:
        raise click.ClickException("Firebase is not configured.")
    try:
        users = db.session.scalars(select(User).order_by(User.id)).all()
        open_assignments = {
            user.id: count_open_assignments(user.id) for user in users if user.role == "Staff"
        }
        logins = list(auth.list_users(app=firebase_app).iterate_all())
    except Exception as error:
        raise click.ClickException(
            f"The accounts could not be read ({type(error).__name__})."
        ) from error

    problems, notes = compare_accounts(users, logins, open_assignments)
    click.echo(f"{len(users)} users in PostgreSQL, {len(logins)} accounts in Firebase.")
    for text in notes:
        click.echo(f"Note: {text}")
    for text in problems:
        click.echo(f"PROBLEM: {text}")
    if problems:
        raise click.ClickException("Nothing was changed. Please check these accounts.")
    click.echo("Both systems match.")
