import os
import unittest
from unittest.mock import patch

from database import supabase_client


class SupabaseAuthClientTests(unittest.TestCase):
    def setUp(self):
        supabase_client.reset_for_tests()

    def tearDown(self):
        supabase_client.reset_for_tests()

    def test_auth_client_falls_back_to_service_role_key(self):
        with patch.dict(
            os.environ,
            {
                "SUPABASE_URL": "https://example.supabase.co",
                "SUPABASE_ANON_KEY": "",
                "SUPABASE_SERVICE_ROLE_KEY": "test-service-role-key",
            },
            clear=False,
        ), patch.object(supabase_client, "create_client", return_value=object()) as create_client:
            supabase_client.auth_client()

        create_client.assert_called_once_with(
            "https://example.supabase.co",
            "test-service-role-key",
        )
