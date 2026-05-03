"""Tests for the Twitter residential proxy enforcement (demand 003 #1)."""

from __future__ import annotations

import asyncio
import os
import unittest
from unittest.mock import patch


class TwitterProxySettingsTests(unittest.TestCase):
    def test_settings_has_twitter_proxy_field(self) -> None:
        """The Settings model should expose `twitter_proxy_url`."""
        from src.config import Settings

        self.assertIn("twitter_proxy_url", Settings.model_fields)

    def test_settings_has_generic_proxy_fallback_field(self) -> None:
        """The generic `PROXY_URL` fallback should be available."""
        from src.config import Settings

        self.assertIn("proxy_url", Settings.model_fields)

    def test_settings_loads_twitter_proxy_from_env(self) -> None:
        """`TWITTER_PROXY_URL` env var must populate the field."""
        from src.config import Settings

        url = "http://u:p@host:1080"
        with patch.dict(os.environ, {"TWITTER_PROXY_URL": url}):
            s = Settings(_env_file=None)
            self.assertEqual(s.twitter_proxy_url, url)

    def test_settings_normalizes_provider_proxy_format(self) -> None:
        """Provider shorthand host:port:user:pass should be accepted."""
        from src.config import Settings

        raw = "192.0.2.1:8080:USER:PASS"
        expected = "http://USER:PASS@192.0.2.1:8080"
        with patch.dict(os.environ, {"TWITTER_PROXY_URL": raw}):
            s = Settings(_env_file=None)
            self.assertEqual(s.twitter_proxy_url, expected)

    def test_settings_url_encodes_normalized_proxy_credentials(self) -> None:
        """Credentials in shorthand format may contain URL-special characters."""
        from src.config import Settings

        raw = "proxy.example.com:8080:user@example:p/a:ss"
        expected = "http://user%40example:p%2Fa%3Ass@proxy.example.com:8080"
        with patch.dict(os.environ, {"TWITTER_PROXY_URL": raw}):
            s = Settings(_env_file=None)
            self.assertEqual(s.twitter_proxy_url, expected)

    def test_resolved_twitter_proxy_falls_back_to_proxy_url(self) -> None:
        """`PROXY_URL` should be used when `TWITTER_PROXY_URL` is empty."""
        from src.config import Settings

        with patch.dict(
            os.environ,
            {"PROXY_URL": "http://127.0.0.1:7897", "TWITTER_PROXY_URL": ""},
        ):
            s = Settings(_env_file=None)
            self.assertEqual(s.resolved_twitter_proxy_url, "http://127.0.0.1:7897")

    def test_twitter_proxy_takes_precedence_over_proxy_url(self) -> None:
        """A dedicated Twitter proxy should override the generic proxy."""
        from src.config import Settings

        with patch.dict(
            os.environ,
            {
                "PROXY_URL": "http://127.0.0.1:7897",
                "TWITTER_PROXY_URL": "http://u:p@twitter-proxy:1080",
            },
        ):
            s = Settings(_env_file=None)
            self.assertEqual(
                s.resolved_twitter_proxy_url, "http://u:p@twitter-proxy:1080"
            )


class CreateClientProxyTests(unittest.TestCase):
    def test_create_client_raises_when_all_proxy_config_is_unset(self) -> None:
        """create_client must hard-fail when no Twitter-capable proxy is configured."""
        from src import auth

        with patch.object(auth.settings, "twitter_proxy_url", ""), patch.object(
            auth.settings, "proxy_url", ""
        ):
            with self.assertRaises(RuntimeError) as ctx:
                asyncio.run(auth.create_client())
            self.assertIn("TWITTER_PROXY_URL or PROXY_URL", str(ctx.exception))


class SanitizeProxyUrlTests(unittest.TestCase):
    def test_masks_userinfo(self) -> None:
        from src.auth import _sanitize_proxy_url

        masked = _sanitize_proxy_url("http://user:pass@proxy.example.com:8080")
        self.assertNotIn("user", masked)
        self.assertNotIn("pass", masked)
        self.assertIn("proxy.example.com", masked)
        self.assertIn("8080", masked)
        self.assertIn("***", masked)

    def test_passes_url_without_credentials_unchanged(self) -> None:
        from src.auth import _sanitize_proxy_url

        self.assertEqual(_sanitize_proxy_url("http://127.0.0.1:8080"), "http://127.0.0.1:8080")

    def test_handles_empty_string(self) -> None:
        from src.auth import _sanitize_proxy_url

        self.assertEqual(_sanitize_proxy_url(""), "(none)")


if __name__ == "__main__":
    unittest.main()
