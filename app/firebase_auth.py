"""
app/firebase_auth.py

Purpose: Verifies Firebase ID tokens sent by the browser, using the Firebase
Admin SDK (Member 3).

These functions are used by the rest of the app:

    init_firebase(app)
        Called once by create_app(). Starts the Firebase Admin SDK with the
        service-account key file named by FIREBASE_CREDENTIALS_PATH (.env).

    verify_bearer_token(authorization_header)
        Takes the request's "Authorization" header ("Bearer <ID token>") and
        returns the VERIFIED Firebase uid, or None. Raises FirebaseUnavailable
        if Firebase cannot be reached.

    inactive_firebase_uids(uids)
        Tells which of these accounts cannot log in, because they were
        disabled or deleted in the Firebase Console.

How a request is checked
------------------------
1. The browser logs in with Firebase (email + password are handled by
   Firebase only; CampusConnect never sees or stores passwords).
2. The browser sends "Authorization: Bearer <Firebase ID token>".
3. verify_bearer_token() checks the token's signature, expiry, issuer and
   audience (this Firebase project) and that it was not revoked, and returns
   the uid inside it.
4. The API route then looks up users.firebase_uid = uid and uses the ROLE
   STORED IN THE DATABASE (Student / Staff / Admin). Roles or ids sent by the
   browser, and custom claims inside the token, are never used.

Fail closed: nobody is let in unless Firebase has confirmed the login.
- No login, a bad login, or Firebase is not configured: verify_bearer_token()
  returns None, which the API turns into HTTP 401.
- Firebase cannot be reached: FirebaseUnavailable, which app/errors.py turns
  into HTTP 503. The login may be fine, so "please log in" would be misleading.
Tokens and credentials are never written to the log.
"""

import os

import firebase_admin
from firebase_admin import auth, credentials, exceptions
from flask import current_app
from google.auth.exceptions import TransportError

# Our own named Firebase app, so we never clash with any other user of the
# SDK in the same process.
FIREBASE_APP_NAME = "campusconnect"

# Where create_app() keeps the initialised Firebase app (None = not ready).
EXTENSION_KEY = "firebase_admin"

# Firebase ID tokens are about 1 KB. Anything far bigger is not a real token.
MAX_TOKEN_LENGTH = 8192

# Accept a small difference between this computer's clock and Google's.
# Without it, a token that was issued a second ago can be refused as "used too
# early" when this computer's clock is slightly slow.
CLOCK_SKEW_SECONDS = 10

# users.firebase_uid is VARCHAR(128); Firebase uids are at most 128 characters.
MAX_UID_LENGTH = 128

# Errors of the SDK that mean "Firebase could not be asked", not "bad login".
CONNECTION_ERRORS = (
    auth.CertificateFetchError,  # Google's public keys could not be downloaded
    TransportError,  # no connection to Google
    exceptions.UnavailableError,
    exceptions.DeadlineExceededError,  # no answer in time
    exceptions.InternalError,  # Firebase itself has a problem
)


class FirebaseUnavailable(Exception):
    """The login could not be checked, because Firebase cannot be reached."""


# ---------------------------------------------------------------------------
# 1. Start the Firebase Admin SDK
# ---------------------------------------------------------------------------
def _resolve_path(app, path):
    """A relative path is read from the project root (the folder of run.py)."""
    if os.path.isabs(path):
        return path
    project_root = os.path.dirname(app.root_path)
    return os.path.join(project_root, path)


def init_firebase(app):
    """Start the Firebase Admin SDK for this Flask app.

    Stores the Firebase app in app.extensions["firebase_admin"], or None if
    Firebase cannot be started. The Flask app still starts in that case, but
    every login is refused (401) until the problem is fixed. The reason is
    logged, WITHOUT the file path's contents or any key material.
    """
    app.extensions[EXTENSION_KEY] = None

    configured_path = app.config.get("FIREBASE_CREDENTIALS_PATH")
    if not configured_path:
        app.logger.warning(
            "Firebase is not configured (FIREBASE_CREDENTIALS_PATH is empty). "
            "All API logins will be refused with 401."
        )
        return None

    path = _resolve_path(app, configured_path)
    if not os.path.isfile(path):
        app.logger.warning(
            "Firebase is not configured: FIREBASE_CREDENTIALS_PATH does not "
            "point to an existing file. All API logins will be refused with 401."
        )
        return None

    try:
        firebase_app = firebase_admin.get_app(FIREBASE_APP_NAME)
    except ValueError:
        # Not started yet in this process: start it now.
        try:
            credential = credentials.Certificate(path)
            firebase_app = firebase_admin.initialize_app(
                credential, name=FIREBASE_APP_NAME
            )
        except Exception as error:  # noqa: BLE001 - never crash start-up
            # Only the error TYPE is logged: messages about a broken key file
            # could contain parts of the file.
            app.logger.error(
                "Firebase could not be started (%s). Check the service-account "
                "file named by FIREBASE_CREDENTIALS_PATH. All API logins will "
                "be refused with 401.",
                type(error).__name__,
            )
            return None

    app.extensions[EXTENSION_KEY] = firebase_app
    app.logger.info("Firebase Admin SDK is ready.")
    return firebase_app


# ---------------------------------------------------------------------------
# 2. Verify the token of one request
# ---------------------------------------------------------------------------
def _token_from_header(authorization_header):
    """Return the token from "Bearer <token>", or None if the header is not
    exactly in that form."""
    if not isinstance(authorization_header, str):
        return None
    parts = authorization_header.split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1]
    if not token or len(token) > MAX_TOKEN_LENGTH:
        return None
    return token


def verify_bearer_token(authorization_header):
    """Return the verified Firebase uid of the caller, or None.

    None is returned when the header is missing or malformed, Firebase is not
    configured, or the token is invalid, expired, revoked, belongs to a
    disabled account or to another Firebase project. Every one of these
    becomes HTTP 401 in the API.

    Raises FirebaseUnavailable (HTTP 503) if Firebase cannot be reached.
    """
    token = _token_from_header(authorization_header)
    if token is None:
        return None

    firebase_app = current_app.extensions.get(EXTENSION_KEY)
    if firebase_app is None:
        current_app.logger.warning("Login refused: Firebase is not configured.")
        return None

    try:
        decoded = auth.verify_id_token(
            token,
            app=firebase_app,
            check_revoked=True,
            clock_skew_seconds=CLOCK_SKEW_SECONDS,
        )
    except auth.ExpiredIdTokenError:
        current_app.logger.info("Login refused: the Firebase ID token has expired.")
        return None
    except auth.RevokedIdTokenError:
        current_app.logger.info("Login refused: the Firebase ID token was revoked.")
        return None
    except auth.UserDisabledError:
        current_app.logger.info("Login refused: the Firebase account is disabled.")
        return None
    except CONNECTION_ERRORS as error:
        current_app.logger.error(
            "Login refused: Firebase cannot be reached (%s).", type(error).__name__
        )
        raise FirebaseUnavailable from None
    except (auth.InvalidIdTokenError, ValueError):
        current_app.logger.info("Login refused: the Firebase ID token is invalid.")
        return None
    except Exception as error:  # noqa: BLE001 - fail closed on anything else
        current_app.logger.error(
            "Login refused: unexpected error while verifying a Firebase ID "
            "token (%s).",
            type(error).__name__,
        )
        return None

    uid = decoded.get("uid") if isinstance(decoded, dict) else None
    if not isinstance(uid, str) or not uid or len(uid) > MAX_UID_LENGTH:
        current_app.logger.warning("Login refused: the verified token has no valid uid.")
        return None
    return uid


# ---------------------------------------------------------------------------
# 3. Accounts that cannot log in
# ---------------------------------------------------------------------------
def inactive_firebase_uids(uids):
    """Return the set of uids that are disabled or deleted in Firebase.

    The database has no "active" column: an admin switches an account off in
    Firebase (set_account_active() in app/user_accounts.py), and then its login
    is refused (see above). Returns None if Firebase cannot be asked. Nothing
    is changed in Firebase here.
    """
    uids = sorted(set(uids))
    if not uids:
        return set()
    firebase_app = current_app.extensions.get(EXTENSION_KEY)
    if firebase_app is None:
        return None
    active = set()
    try:
        for start in range(0, len(uids), 100):  # Firebase allows 100 at a time
            result = auth.get_users(
                [auth.UidIdentifier(uid) for uid in uids[start:start + 100]],
                app=firebase_app,
            )
            active.update(user.uid for user in result.users if not user.disabled)
    except Exception as error:  # noqa: BLE001 - the caller decides what to do
        current_app.logger.error(
            "Could not check accounts in Firebase (%s).", type(error).__name__
        )
        return None
    return set(uids) - active


# ---------------------------------------------------------------------------
# 4. Public web-app settings for the browser (login page)
# ---------------------------------------------------------------------------
# Firebase Web SDK option name -> setting in config.py / .env.
# Only these PUBLIC values are ever sent to the browser. The service-account
# key (FIREBASE_CREDENTIALS_PATH) is never read or sent here.
WEB_CONFIG_SETTINGS = {
    "apiKey": "FIREBASE_WEB_API_KEY",
    "authDomain": "FIREBASE_WEB_AUTH_DOMAIN",
    "projectId": "FIREBASE_WEB_PROJECT_ID",
    "appId": "FIREBASE_WEB_APP_ID",
}


def firebase_web_config(app):
    """Return the public Firebase web config for the browser, or None if any
    of the four settings is missing (the login page then says that login is
    not available yet)."""
    config = {
        option: (app.config.get(setting) or "").strip()
        for option, setting in WEB_CONFIG_SETTINGS.items()
    }
    if not all(config.values()):
        return None
    return config
