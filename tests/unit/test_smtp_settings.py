import os
import unittest
from unittest.mock import patch

from infrastructure.notifications.smtp_mailer import load_smtp_settings


class SMTPSettingsTests(unittest.TestCase):
    def test_validation_errors_do_not_expose_smtp_secret(self):
        marker = "OnlyTest123!"
        with patch.dict(os.environ, {"APP_ENV": "development", "SMTP_HOST": "localhost",
            "SMTP_USERNAME": "", "SMTP_PASSWORD": marker}, clear=True):
            with self.assertRaises(ValueError) as caught:
                load_smtp_settings()
        self.assertNotIn(marker, str(caught.exception))

    def test_production_requires_explicit_host_and_tls(self):
        for values in ({"APP_ENV": "production"}, {"APP_ENV": "production",
                       "SMTP_HOST": "smtp.example.com", "SMTP_STARTTLS": "false"}):
            with self.subTest(values=values), patch.dict(os.environ, values, clear=True):
                with self.assertRaises(ValueError):
                    load_smtp_settings()

    def test_valid_password_remains_redacted_in_settings_representation(self):
        marker = "synthetic-private-marker-not-a-real-password-2026"
        with patch.dict(os.environ, {"APP_ENV": "production", "SMTP_HOST": "smtp.example.com",
            "SMTP_USERNAME": "reservas", "SMTP_PASSWORD": marker}, clear=True):
            settings = load_smtp_settings()
        self.assertNotIn(marker, repr(settings))
        self.assertTrue(settings.starttls)
