from __future__ import annotations

import json
import tempfile
import unittest
from asyncio import run
from pathlib import Path
from types import SimpleNamespace

import httpx

from src.auth import (
    _coerce_cookie_name_map,
    _install_cookie_conflict_workaround,
    _install_transaction_workaround,
    _is_nonfatal_session_error,
    _load_cookies_into_client,
)


class AuthCookieTests(unittest.TestCase):
    def test_coerce_cookie_name_map_accepts_cookie_record_list(self) -> None:
        cookie_map = _coerce_cookie_name_map(
            [
                {"name": "auth_token", "value": "token"},
                {"name": "ct0", "value": "csrf"},
            ]
        )

        self.assertEqual(cookie_map["auth_token"], "token")
        self.assertEqual(cookie_map["ct0"], "csrf")

    def test_load_cookies_into_client_supports_browser_export_format(self) -> None:
        client = SimpleNamespace(http=SimpleNamespace(cookies=httpx.Cookies()))
        payload = [
            {"name": "auth_token", "value": "token", "domain": ".x.com", "path": "/"},
            {"name": "ct0", "value": "csrf", "domain": ".x.com", "path": "/"},
            {"name": "ct0", "value": "newer", "domain": ".x.com", "path": "/"},
        ]

        with tempfile.TemporaryDirectory() as tmp_dir:
            cookie_path = Path(tmp_dir) / "cookies.json"
            cookie_path.write_text(json.dumps(payload), encoding="utf-8")

            loaded = _load_cookies_into_client(client, cookie_path)

        self.assertEqual(loaded, 2)
        self.assertEqual(client.http.cookies.get("auth_token"), "token")
        self.assertEqual(client.http.cookies.get("ct0"), "newer")

    def test_cookie_conflict_workaround_returns_preferred_cookie_and_prunes_duplicates(
        self,
    ) -> None:
        cookies = httpx.Cookies()
        cookies.set("guest_id_ads", "legacy", domain=".twitter.com", path="/")
        cookies.set("guest_id_ads", "fresh", domain=".x.com", path="/")
        cookies.set("auth_token", "token", domain=".x.com", path="/")
        client = SimpleNamespace(http=SimpleNamespace(cookies=cookies))

        _install_cookie_conflict_workaround(client)

        cookie_map = dict(client.http.cookies)

        self.assertEqual(cookie_map["guest_id_ads"], "fresh")
        self.assertEqual(cookie_map["auth_token"], "token")
        guest_matches = [
            cookie
            for cookie in client.http.cookies.jar
            if cookie.name == "guest_id_ads"
        ]
        self.assertEqual(len(guest_matches), 1)

    def test_transaction_workaround_disables_generation_after_key_byte_failure(
        self,
    ) -> None:
        transaction = SimpleNamespace(
            init=self._failing_init,
            generate_transaction_id=self._unexpected_generate,
            home_page_response=None,
        )
        client = SimpleNamespace(client_transaction=transaction)

        _install_transaction_workaround(client)
        run(transaction.init(None, {}))

        self.assertTrue(transaction._xnews_transaction_disabled)
        self.assertTrue(transaction.home_page_response)
        self.assertEqual(transaction.generate_transaction_id("GET", "/foo"), "")

    def test_nonfatal_session_error_matches_current_twikit_failures(self) -> None:
        self.assertTrue(
            _is_nonfatal_session_error(Exception("Couldn't get KEY_BYTE indices"))
        )
        self.assertTrue(
            _is_nonfatal_session_error(
                Exception(
                    'status: 404, message: "{"errors":[{"message":"Sorry, that page does not exist","code":34}]}"'
                )
            )
        )
        self.assertFalse(
            _is_nonfatal_session_error(Exception("status: 401 unauthorized"))
        )

    @staticmethod
    async def _failing_init(_session: object, _headers: dict[str, str]) -> None:
        raise Exception("Couldn't get KEY_BYTE indices")

    @staticmethod
    def _unexpected_generate(**_kwargs: object) -> str:
        raise AssertionError(
            "generate_transaction_id should not be called after disable"
        )


if __name__ == "__main__":
    unittest.main()
