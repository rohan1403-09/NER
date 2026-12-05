import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("JWT_SECRET", "test-jwt-secret-that-is-long-enough")

import services


class BrevoEmailTests(unittest.TestCase):
    @patch.dict(os.environ, {
        "EMAIL_MODE": "brevo_api",
        "BREVO_API_KEY": "test-api-key",
        "EMAIL_FROM": "verified@example.com",
    })
    @patch("services.httpx.post")
    def test_sends_email_through_brevo_api(self, post):
        response = Mock()
        post.return_value = response

        services.send_email("user@example.com", "OTP", "Your code is 123456")

        post.assert_called_once_with(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": "test-api-key", "accept": "application/json"},
            json={
                "sender": {"email": "verified@example.com"},
                "to": [{"email": "user@example.com"}],
                "subject": "OTP",
                "textContent": "Your code is 123456",
            },
            timeout=12,
        )
        response.raise_for_status.assert_called_once_with()

    @patch.dict(os.environ, {"EMAIL_MODE": "brevo_api", "BREVO_API_KEY": ""})
    @patch("services.httpx.post")
    def test_requires_api_key_and_verified_sender(self, post):
        with self.assertRaisesRegex(RuntimeError, "BREVO_API_KEY and EMAIL_FROM"):
            services.send_email("user@example.com", "OTP", "Your code is 123456")

        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
