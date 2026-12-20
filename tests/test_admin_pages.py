"""
tests/test_admin_pages.py

Purpose: Automated tests for the Admin Module pages (app/routes/admin.py).

No database and no Firebase are needed: the pages are empty shells that the
browser fills from the Admin API after the login check.
"""

import re
import unittest

from app import create_app
from test_student_pages import TestConfig


class AdminPagesTest(unittest.TestCase):

    # Every page with its own script.
    PAGES = {
        "/admin/": "admin-dashboard.js",
        "/admin/complaints": "admin-complaints.js",
        "/admin/complaints/5": "admin-complaint-detail.js",
        "/admin/staff": "admin-staff.js",
        "/admin/staff/5": "admin-staff-detail.js",
        "/admin/users": "admin-users.js",
        "/admin/users/new": "admin-user-new.js",
        "/admin/users/5": "admin-user-detail.js",
        "/admin/departments": "admin-departments.js",
        "/admin/reports": "admin-reports.js",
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
                self.assertIn('src="/static/js/' + script + '"', html)
                self.assertIn('<body data-auth="checking">', html)
                self.assertIn('id="logout-button"', html)
                self.assertIn('id="firebase-web-config"', html)
                self.assertIn('type="module" id="auth-module" src="/static/js/auth.js"', html)
                self.assertIn('src="/static/js/admin-common.js"', html)

    def test_no_broken_links(self):
        for url in self.PAGES:
            for link in set(re.findall(r'(?:href|src)="(/[^"]*)"', self.html(url))):
                with self.subTest(page=url, link=link):
                    response = self.client.get(link, follow_redirects=True)
                    self.assertEqual(response.status_code, 200)
                    response.close()

    def test_every_admin_page_is_tested(self):
        pages = [r for r in self.app.url_map.iter_rules() if r.endpoint.startswith("admin.")]
        self.assertEqual(len(pages), len(self.PAGES))

    def test_detail_pages_pass_the_id_to_the_script(self):
        self.assertIn('data-complaint-id="5"', self.html("/admin/complaints/5"))
        self.assertIn('data-staff-id="5"', self.html("/admin/staff/5"))
        self.assertIn('data-user-id="5"', self.html("/admin/users/5"))
        self.assertEqual(self.client.get("/admin/complaints/abc").status_code, 404)

    def test_pages_are_not_kept_and_contain_no_secrets(self):
        self.app.config["FIREBASE_CREDENTIALS_PATH"] = "C:/keys/private-key.json"
        for url in self.PAGES:
            self.assertEqual(self.client.get(url).headers["Cache-Control"], "no-store")
            for secret in ("private-key.json", "test-secret-key", "test:test@"):
                self.assertNotIn(secret, self.html(url))


if __name__ == "__main__":
    unittest.main()
