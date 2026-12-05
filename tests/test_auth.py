"""UC-01 Log In, access control (A12) and secure authentication (A13)."""
import time

import seed
from models import AuditLog

from .base import BaseTest

NEW_DRIVER = {"name": "New Driver", "email": "new@example.test", "phone": "0551234567",
              "password": "abcdefgh1", "confirm": "abcdefgh1"}


class LoginTests(BaseTest):
    def test_01_driver_login(self):
        """TC-01 | UC-01 | A driver logs in with e-mail and password."""
        _, page = self.login("driver@chargespot.test", seed.DRIVER_PASSWORD)
        self.assertIn("Welcome, Khalid Driver", page)

    def test_02_wrong_password(self):
        """TC-02 | UC-01 | A wrong password is rejected with a message."""
        _, page = self.login("driver@chargespot.test", "wrong-password")
        self.assertIn("Incorrect e-mail or password", page)

    def test_03_admin_two_steps(self):
        """TC-03 | UC-01 | An admin needs a second verification code."""
        client, page = self.login("admin@chargespot.test", seed.ADMIN_PASSWORD)
        self.assertIn("Second Verification Step", page)
        self.assertEqual(client.get("/admin/").status_code, 302)
        self.assertIn("Incorrect verification code",
                      self.post(client, "/verify", {"code": "abc"}))
        self.assertEqual(self.admin().get("/admin/").status_code, 200)

    def test_04_lockout(self):
        """TC-04 | UC-01 | Five failed attempts lock the account temporarily."""
        for _ in range(5):
            self.login("driver@chargespot.test", "wrong-password")
        _, page = self.login("driver@chargespot.test", seed.DRIVER_PASSWORD)
        self.assertIn("locked for 15 minutes", page)

    def test_05_session_expires(self):
        """TC-05 | UC-01 | An inactive session expires."""
        client = self.driver()
        with client.session_transaction() as session:
            session["lastSeen"] = time.time() - 3601
        self.assertIn("session expired", self.get(client, "/driver/"))

    def test_06_role_permissions(self):
        """TC-06 | UC-21 | A role without permission sees Access Denied."""
        self.assertIn("Access Denied", self.get(self.admin("operator@chargespot.test"),
                                                "/admin/accounts"))
        self.assertIn("Access Denied", self.get(self.driver(), "/admin/"))

    def test_53_arabic_interface(self):
        """TC-53 | All | The interface switches to Arabic, right to left, and back."""
        client = self.app.test_client()
        response = client.get("/language/ar?next=/login")
        self.assertTrue(response.location.endswith("/login"))
        page = self.get(client, "/login")
        self.assertIn('dir="rtl"', page)
        self.assertIn("تسجيل الدخول", page)
        for trick in ("//example.com", "/%09/example.com", "/%5Cexample.com"):  # never leave the site
            self.assertEqual(client.get("/language/en?next=" + trick).location, "/")
        self.assertIn('dir="ltr"', self.get(client, "/login"))

    def test_07_csrf(self):
        """TC-07 | UC-01 | A form without the security token is refused."""
        self.assertEqual(self.app.test_client().post("/login", data={}).status_code, 400)


class RegistrationTests(BaseTest):
    def test_08_register(self):
        """TC-08 | UC-02 | A new driver creates an account; the password is hashed."""
        page = self.post(self.app.test_client(), "/register", NEW_DRIVER)
        self.assertIn("Welcome, New Driver", page)
        user = self.user("new@example.test")
        self.assertNotIn(NEW_DRIVER["password"], user.passwordHash)
        self.assertTrue(AuditLog.query.filter_by(actorId=user.userId).count())

    def test_09_register_invalid(self):
        """TC-09 | UC-02 | Invalid data shows a clear message for each field."""
        page = self.post(self.app.test_client(), "/register",
                         {"name": "", "email": "x", "phone": "ab", "password": "1"})
        for message in ("full name", "valid e-mail", "9 to 15 digits", "at least 8"):
            self.assertIn(message, page)
