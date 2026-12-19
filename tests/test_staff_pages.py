"""
tests/test_staff_pages.py

Purpose: Automated tests for the Staff Module pages (app/routes/staff.py).

No database and no Firebase are needed: the pages are empty shells that the
browser fills from the Staff API after the login check.
"""

import pathlib
import re
import unittest

from app import create_app
from test_student_pages import TestConfig

STATIC_JS = pathlib.Path(__file__).resolve().parent.parent / "app" / "static" / "js"


class StaffPagesTest(unittest.TestCase):

    # Page address -> the script that fills it.
    PAGES = {
        "/staff/": "staff-dashboard.js",
        "/staff/complaints": "staff-complaints.js",
        "/staff/complaints/7": "staff-complaint-detail.js",
    }

    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()

    def html(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return response.get_data(as_text=True)

    def test_every_page_is_hidden_until_the_login_is_checked(self):
        for url, script in self.PAGES.items():
            with self.subTest(url=url):
                html = self.html(url)
                self.assertIn('<body data-auth="checking">', html)
                self.assertIn('id="logout-button"', html)
                self.assertIn('id="firebase-web-config"', html)
                self.assertIn('type="module" id="auth-module" src="/static/js/auth.js"', html)
                # The shared script must load before the page script.
                self.assertLess(html.index("/static/js/staff-common.js"),
                                html.index("/static/js/" + script))

    def test_no_sample_data(self):
        for url in self.PAGES:
            self.assertNotIn("sample", self.html(url).lower())

    def test_elements_used_by_the_scripts_exist(self):
        for url, script in self.PAGES.items():
            html = self.html(url)
            source = (STATIC_JS / script).read_text(encoding="utf-8")
            for element_id in re.findall(r'getElementById\("([^"]+)"\)', source):
                self.assertIn('id="%s"' % element_id, html, script)

    def test_detail_page_has_the_complaint_number_and_note_limit(self):
        html = self.html("/staff/complaints/7")
        self.assertIn('data-complaint-id="7" data-note-max="1000"', html)
        self.assertEqual(self.client.get("/staff/complaints/abc").status_code, 404)

    def test_no_broken_links(self):
        for url in self.PAGES:
            for link in set(re.findall(r'(?:href|src)="(/[^"]*)"', self.html(url))):
                with self.subTest(page=url, link=link):
                    response = self.client.get(link, follow_redirects=True)
                    self.assertEqual(response.status_code, 200)
                    response.close()

    def test_pages_are_not_kept_and_contain_no_secrets(self):
        self.app.config["FIREBASE_CREDENTIALS_PATH"] = "C:/keys/private-key.json"
        for url in self.PAGES:
            self.assertEqual(self.client.get(url).headers["Cache-Control"], "no-store")
            for secret in ("private-key.json", "test-secret-key", "test:test@"):
                self.assertNotIn(secret, self.html(url))


if __name__ == "__main__":
    unittest.main()
