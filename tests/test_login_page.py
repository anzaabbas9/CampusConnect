"""
tests/test_login_page.py

Purpose: Automated tests for the login page (/login) and the PUBLIC Firebase
web config it receives.

Run from the project root, inside the activated virtual environment:
    python -m pytest

No real Firebase and no database are used: the values below are made up.
The JavaScript itself runs only in a browser, so these tests check the page,
the config that is sent, and that nothing private is ever sent.
"""

import json
import pathlib
import re
import unittest

from app import create_app
from app.firebase_auth import firebase_web_config
from config import Config

STATIC_JS = pathlib.Path(__file__).resolve().parent.parent / "app" / "static" / "js"


class NotConfigured(Config):
    TESTING = True
    SECRET_KEY = "test-secret-key-do-not-leak"
    SQLALCHEMY_DATABASE_URI = "postgresql+psycopg://test:db-password@localhost:5432/test_unused"
    FIREBASE_CREDENTIALS_PATH = None
    FIREBASE_WEB_API_KEY = None
    FIREBASE_WEB_AUTH_DOMAIN = None
    FIREBASE_WEB_PROJECT_ID = None
    FIREBASE_WEB_APP_ID = None


class Configured(NotConfigured):
    FIREBASE_WEB_API_KEY = "fake-public-api-key"
    FIREBASE_WEB_AUTH_DOMAIN = "fake-project.firebaseapp.test"
    FIREBASE_WEB_PROJECT_ID = "fake-project"
    FIREBASE_WEB_APP_ID = "1:0:web:fake"


def get_login(config_class, **settings):
    app = create_app(config_class)
    app.config.update(settings)
    response = app.test_client().get("/login")
    return response, response.get_data(as_text=True)


def embedded_config(html):
    """The JSON that the browser reads from the page."""
    return json.loads(re.search(
        r'<script type="application/json" id="firebase-web-config">(.*?)</script>',
        html, re.DOTALL).group(1))


class LoginPageTest(unittest.TestCase):

    def test_page_has_email_and_password_form(self):
        response, html = get_login(Configured)
        self.assertEqual(response.status_code, 200)
        self.assertIn('type="email"', html)
        self.assertIn('type="password"', html)
        self.assertIn('id="logout-button"', html)
        self.assertIn('type="module" id="login-module" src="/static/js/login.js"', html)
        self.assertNotIn("Firebase is not configured", html)

    def test_every_element_used_by_login_js_exists(self):
        _, html = get_login(Configured)
        for name in ("login.js", "login-offline.js"):
            script = (STATIC_JS / name).read_text(encoding="utf-8")
            for element_id in re.findall(r'getElementById\("([^"]+)"\)', script):
                self.assertIn('id="%s"' % element_id, html)

    def test_message_for_a_missing_connection_is_ready_before_login_js(self):
        _, html = get_login(Configured)
        self.assertRegex(html, r'<div id="login-offline"[^>]* hidden>')
        self.assertLess(html.index("js/login-offline.js"), html.index("js/login.js"))
        # Without a Firebase config the page already shows another message.
        self.assertNotIn("login-offline.js", get_login(NotConfigured)[1])

    def test_login_js_only_continues_after_the_server_accepts_the_login(self):
        script = (STATIC_JS / "login.js").read_text(encoding="utf-8")
        self.assertIn('fetch("/api/me"', script)
        # The server's role decides which dashboard opens.
        self.assertIn('{ Student: "/student/", Staff: "/staff/", Admin: "/admin/" }', script)
        # ?next= may only lead to this site's own pages for that role.
        self.assertIn("url.origin === window.location.origin", script)
        self.assertIn("url.pathname.startsWith(home)", script)

    def test_browser_files_never_log_anything(self):
        """A console message could contain a token or personal data."""
        for path in STATIC_JS.glob("*.js"):
            self.assertNotIn("console.", path.read_text(encoding="utf-8"), path.name)

    def test_user_cannot_choose_a_role(self):
        _, html = get_login(Configured)
        names = set(re.findall(r'<(?:input|select|textarea)[^>]*\bname="([^"]+)"', html))
        self.assertEqual(names, {"email", "password"})

    def test_form_can_never_put_the_password_in_the_url(self):
        _, html = get_login(Configured)
        self.assertRegex(html, r'<form id="login-form" method="post"')
        self.assertRegex(html, r'<fieldset id="login-fields"[^>]* disabled>')
        # Flask does not accept the password: logins go to Firebase only.
        client = create_app(Configured).test_client()
        self.assertEqual(client.post("/login", data={"password": "x"}).status_code, 405)

    def test_page_explains_when_firebase_is_not_configured(self):
        response, html = get_login(NotConfigured)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Login is not available yet because Firebase is not configured.", html)
        self.assertIsNone(embedded_config(html))

    def test_login_scripts_are_served(self):
        client = create_app(NotConfigured).test_client()
        for name in ("firebase-init.js", "auth.js", "login.js", "login-offline.js"):
            response = client.get("/static/js/" + name)
            self.assertEqual(response.status_code, 200, name)
            self.assertIn("javascript", response.content_type, name)
            response.close()


class PublicConfigTest(unittest.TestCase):

    def test_only_the_four_public_values_are_sent(self):
        _, html = get_login(Configured)
        self.assertEqual(embedded_config(html), {
            "apiKey": "fake-public-api-key",
            "authDomain": "fake-project.firebaseapp.test",
            "projectId": "fake-project",
            "appId": "1:0:web:fake",
        })

    def test_no_server_secret_reaches_the_page(self):
        _, html = get_login(Configured, FIREBASE_CREDENTIALS_PATH="C:/keys/private-key.json")
        for secret in ("private-key.json", "FIREBASE_CREDENTIALS_PATH",
                       "test-secret-key-do-not-leak", "db-password"):
            self.assertNotIn(secret, html)

    def test_incomplete_config_counts_as_not_configured(self):
        for setting in ("FIREBASE_WEB_API_KEY", "FIREBASE_WEB_AUTH_DOMAIN",
                        "FIREBASE_WEB_PROJECT_ID", "FIREBASE_WEB_APP_ID"):
            for empty in (None, "", "   "):
                with self.subTest(setting=setting, value=empty):
                    app = create_app(Configured)
                    app.config[setting] = empty
                    self.assertIsNone(firebase_web_config(app))

    def test_config_values_cannot_break_out_of_the_script_tag(self):
        nasty = "</script><script>alert(1)</script>"
        _, html = get_login(Configured, FIREBASE_WEB_PROJECT_ID=nasty)
        self.assertNotIn("<script>alert(1)", html)
        self.assertEqual(embedded_config(html)["projectId"], nasty)

    def test_browser_files_contain_no_keys(self):
        for path in STATIC_JS.glob("*.js"):
            source = path.read_text(encoding="utf-8")
            self.assertNotIn("PRIVATE KEY", source, path.name)
            self.assertNotRegex(source, r"private_key|client_email", path.name)
            # Google API keys start with "AIza": none may be hard-coded.
            self.assertNotRegex(source, r"AIza[0-9A-Za-z_-]{20,}", path.name)


if __name__ == "__main__":
    unittest.main()
