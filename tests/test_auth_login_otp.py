import os
import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

os.environ.setdefault("JWT_SECRET", "test-jwt-secret-that-is-long-enough")

import auth


class LoginOtpTests(unittest.TestCase):
    def test_registration_without_a_session_uses_supabase_signup_otp(self):
        response = SimpleNamespace(
            user=SimpleNamespace(id="user-id", email="user@example.com"),
            session=None,
        )
        client = SimpleNamespace(auth=SimpleNamespace(sign_up=lambda _: response))

        with patch("auth.auth_client", return_value=client), \
             patch("auth._create_login_challenge") as create_challenge:
            result = auth.register(
                auth.Register(
                    name="Test User",
                    email="user@example.com",
                    password="correct-password",
                    location="Test City",
                )
            )

        self.assertEqual(result, {"otpSent": True, "otpFlow": "signup"})
        create_challenge.assert_not_called()

    def test_registration_with_an_immediate_supabase_session_still_requires_otp(self):
        user = SimpleNamespace(id="user-id", email="user@example.com")
        session = SimpleNamespace(access_token="access-token", refresh_token="refresh-token")
        response = SimpleNamespace(user=user, session=session)
        client = SimpleNamespace(auth=SimpleNamespace(sign_up=lambda _: response))

        with patch("auth.auth_client", return_value=client), \
             patch("auth._sync_profile") as sync_profile, \
             patch("auth._create_login_challenge", return_value="challenge-id") as create_challenge:
            result = auth.register(
                auth.Register(
                    name="Test User",
                    email="user@example.com",
                    password="correct-password",
                    location="Test City",
                )
            )

        self.assertEqual(
            result,
            {"otpSent": True, "otpFlow": "session", "challengeId": "challenge-id"},
        )
        self.assertNotIn("token", result)
        create_challenge.assert_called_once_with(user, "user@example.com", session)
        sync_profile.assert_called_once_with(
            user,
            fallback_email="user@example.com",
            name="Test User",
            location="Test City",
        )

    def test_password_login_returns_only_a_pending_challenge(self):
        response = SimpleNamespace(
            user=SimpleNamespace(id="user-id", email="user@example.com"),
            session=SimpleNamespace(access_token="access-token", refresh_token="refresh-token"),
        )
        client = SimpleNamespace(auth=SimpleNamespace(sign_in_with_password=lambda _: response))

        with patch("auth.auth_client", return_value=client), \
             patch("auth._sync_profile"), \
             patch("auth._create_login_challenge", return_value="challenge-id") as create_challenge:
            result = auth.login(auth.Login(email="user@example.com", password="correct-password"))

        self.assertEqual(result, {"otpSent": True, "challengeId": "challenge-id"})
        self.assertNotIn("token", result)
        create_challenge.assert_called_once_with(response.user, "user@example.com", response.session)

    @patch("auth.services.send_email")
    @patch("auth.services._email_provider", return_value="smtp")
    @patch("auth.db.upsert")
    @patch("auth.secrets.randbelow", return_value=123456)
    @patch("auth.uuid.uuid4", return_value="challenge-id")
    def test_login_challenge_encrypts_session_and_emails_code(
        self, uuid4, randbelow, upsert, email_provider, send_email
    ):
        user = SimpleNamespace(id="user-id", email="user@example.com")
        session = SimpleNamespace(access_token="access-token", refresh_token="refresh-token")

        challenge_id = auth._create_login_challenge(user, user.email, session)

        self.assertEqual(challenge_id, "challenge-id")
        values = upsert.call_args.args[1]
        self.assertNotIn("access-token", values["session_ciphertext"])
        self.assertEqual(
            json.loads(auth._session_fernet().decrypt(values["session_ciphertext"].encode())),
            {"token": "access-token", "refreshToken": "refresh-token"},
        )
        self.assertEqual(values["code_hash"], auth._login_otp_hash(challenge_id, user.email, "123456"))
        send_email.assert_called_once()
        self.assertIn("123456", send_email.call_args.args[2])

    @patch("auth.db.delete")
    @patch("auth.db.update")
    @patch("auth.db.one")
    def test_valid_code_consumes_challenge_and_returns_session(self, one, update, delete):
        challenge_id = "challenge-id"
        email = "user@example.com"
        session = {"token": "access-token", "refreshToken": "refresh-token"}
        one.return_value = {
            "user_id": "user-id",
            "challenge_id": challenge_id,
            "email": email,
            "code_hash": auth._login_otp_hash(challenge_id, email, "123456"),
            "session_ciphertext": auth._session_fernet().encrypt(json.dumps(session).encode()).decode(),
            "attempts": 0,
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
        }

        result = auth.verify_login_otp(
            auth.LoginOtpVerify(challenge_id=challenge_id, otp="123456")
        )

        self.assertEqual(result, session)
        update.assert_called_once()
        delete.assert_called_once_with("login_otp_challenges", filters={"user_id": "user-id"})

    @patch("auth.db.delete")
    @patch("auth.db.update")
    @patch("auth.db.one")
    def test_invalid_code_increments_attempt_count(self, one, update, delete):
        challenge_id = "challenge-id"
        email = "user@example.com"
        one.return_value = {
            "user_id": "user-id",
            "challenge_id": challenge_id,
            "email": email,
            "code_hash": auth._login_otp_hash(challenge_id, email, "123456"),
            "session_ciphertext": "unused",
            "attempts": 0,
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
        }

        with self.assertRaises(HTTPException) as error:
            auth.verify_login_otp(
                auth.LoginOtpVerify(challenge_id=challenge_id, otp="654321")
            )

        self.assertEqual(error.exception.status_code, 401)
        update.assert_called_once()
        delete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
