"""
tests/test_errors_and_headers.py

Purpose: Automated tests for the error pages (app/errors.py), the security
headers (app/security_headers.py) and the settings without debug mode.

Run from the project root, inside the activated virtual environment:
    python -m pytest

No real Firebase and no real database are used.
"""

import logging
import pathlib
import re
import unittest

from app import create_app
from app.security_headers import CONTENT_SECURITY_POLICY, SECURITY_HEADERS
from config import Config

PROJECT = pathlib.Path(__file__).resolve().parent.parent
SECRET_DETAIL = "secret detail of the error"


class NoDebugConfig(Config):
    # TESTING is off on purpose: with it, Flask would raise an unexpected
    # error in the test instead of answering with the 500 page.
    TESTING = False
    DEBUG = False
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    FIREBASE_CREDENTIALS_PATH = None


class ErrorPagesTest(unittest.TestCase):

    def setUp(self):
        self.app = create_app(NoDebugConfig)

        def broken():
            raise RuntimeError(SECRET_DETAIL)

        self.app.add_url_rule("/broken", "broken", broken)
        self.app.add_url_rule("/api/broken", "api_broken", broken)
        self.client = self.app.test_client()

    def test_unknown_page_shows_a_friendly_page(self):
        for path in ("/no-such-page", "/student/no-such-page", "/staff/complaints/abc",
                     "/admin/no-such-page", "/static/no-such-file.js", "/apiary"):
            with self.subTest(path=path):
                response = self.client.get(path)
                html = response.get_data(as_text=True)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.mimetype, "text/html")
                self.assertIn("<h1>Page not found</h1>", html)
                self.assertIn('href="/"', html)  # a way back

    def test_unknown_api_address_answers_with_json(self):
        for path in ("/api", "/api/no-such-thing", "/api/student/no-such-thing",
                     "/api/staff/no-such-thing", "/api/admin/no-such-thing"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.get_json(), {"error": "This address does not exist."})

    def test_wrong_method_keeps_the_allow_header(self):
        page = self.client.post("/login")
        api = self.client.delete("/api/me")
        self.assertEqual((page.status_code, api.status_code), (405, 405))
        self.assertEqual(page.mimetype, "text/html")
        self.assertEqual(api.get_json(), {"error": "This address cannot be used in this way."})
        self.assertIn("GET", page.headers["Allow"])
        self.assertIn("GET", api.headers["Allow"])

    def test_unexpected_error_shows_no_details_but_is_logged(self):
        for path in ("/broken", "/api/broken"):
            with self.subTest(path=path), self.assertLogs(self.app.logger, "ERROR") as logs:
                response = self.client.get(path)
            body = response.get_data(as_text=True)
            self.assertEqual(response.status_code, 500)
            self.assertIn("something went wrong on the server", body)
            for detail in (SECRET_DETAIL, "RuntimeError", "Traceback"):
                self.assertNotIn(detail, body)
            self.assertIn(SECRET_DETAIL, "\n".join(logs.output))
        self.assertEqual(response.mimetype, "application/json")  # /api/broken

    def test_address_is_never_shown_as_html(self):
        html = self.client.get("/<script>alert(1)</script>").get_data(as_text=True)
        self.assertNotIn("alert(1)", html)

    def test_redirects_are_not_changed(self):
        response = self.client.get("/student")  # Flask adds the "/"
        self.assertEqual(response.status_code, 308)
        self.assertTrue(response.headers["Location"].endswith("/student/"))


class SecurityHeadersTest(unittest.TestCase):

    def test_every_answer_has_the_headers(self):
        app = create_app(NoDebugConfig)
        app.add_url_rule("/broken", "broken", lambda: 1 / 0)
        client = app.test_client()
        logging.disable(logging.CRITICAL)  # the 500 below is on purpose
        self.addCleanup(logging.disable, logging.NOTSET)
        for path, status in (("/", 302), ("/login", 200), ("/student/", 200), ("/staff/", 200),
                             ("/admin/", 200), ("/api/me", 401), ("/api/admin/users", 401),
                             ("/static/js/login.js", 200), ("/no-such-page", 404),
                             ("/broken", 500)):
            with self.subTest(path=path):
                response = client.get(path)
                self.assertEqual(response.status_code, status)
                for name, value in SECURITY_HEADERS.items():
                    self.assertEqual(response.headers.getlist(name), [value])
                response.close()

    def test_policy_allows_no_inline_code(self):
        policy = SECURITY_HEADERS["Content-Security-Policy"]
        self.assertNotIn("unsafe-", policy)
        self.assertNotIn("*", policy)
        self.assertEqual(CONTENT_SECURITY_POLICY["frame-ancestors"], "'none'")

    def test_our_pages_and_scripts_follow_the_policy(self):
        """The browser would block these, so a page would stop working."""
        for path in (PROJECT / "app" / "templates").glob("*.html"):
            html = re.sub(r"<!--.*?-->|\{#.*?#\}", "", path.read_text(encoding="utf-8"), flags=re.S)
            with self.subTest(file=path.name):
                self.assertNotRegex(html, r"<style|\sstyle=|\son[a-z]+=|javascript:|<iframe")
                for tag in re.findall(r"<script[^>]*>", html):
                    self.assertTrue("src=" in tag or 'type="application/json"' in tag, tag)
        for path in (PROJECT / "app" / "static" / "js").glob("*.js"):
            source = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertNotRegex(source, r"\beval\(|new Function\(|innerHTML|cssText")
                for address in re.findall(r'from "(https://[^/"]+)', source):
                    self.assertIn(address, CONTENT_SECURITY_POLICY["script-src"])


class WithoutDebugModeTest(unittest.TestCase):

    def test_account_changes_are_still_written_to_the_log(self):
        logger = logging.getLogger("app")
        self.addCleanup(logger.setLevel, logger.level)
        logger.setLevel(logging.NOTSET)
        app = create_app(NoDebugConfig)
        self.assertTrue(app.logger.isEnabledFor(logging.INFO))
        self.assertFalse(app.logger.isEnabledFor(logging.DEBUG))

    def test_example_settings_are_safe(self):
        example = (PROJECT / ".env.example").read_text(encoding="utf-8")
        self.assertRegex(example, r"(?m)^FLASK_DEBUG=0\r?$")


if __name__ == "__main__":
    unittest.main()
