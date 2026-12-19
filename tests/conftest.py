"""
tests/conftest.py

Purpose: Settings that pytest applies before any test file is loaded.

Safety net: automated tests must NEVER use real Firebase credentials.
config.py reads FIREBASE_CREDENTIALS_PATH from the environment / .env when it
is first imported. Setting it to an empty value here, before that import,
means python-dotenv keeps the empty value (it never overrides a variable that
is already set), so no test can load the real service-account file, even if
a test's own config forgets to switch Firebase off.

Every Firebase test uses mocks instead (tests/test_firebase_auth.py).
"""

import os

os.environ["FIREBASE_CREDENTIALS_PATH"] = ""
