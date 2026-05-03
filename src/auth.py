"""Twitter authentication via Twikit with cookie persistence.

Supports two auth methods:
1. Cookie file (PRIMARY) — user extracts cookies from their browser
2. Username/password login (FALLBACK) — uses twikit's internal login flow

Cookie extraction can be automated via Playwright + Brave browser.
"""

from __future__ import annotations

import asyncio
import json
import platform
import subprocess
from collections.abc import Iterable
from contextlib import asynccontextmanager
from http.cookiejar import Cookie
from pathlib import Path
from types import MethodType
from typing import Any, AsyncIterator, cast

import httpx
from twikit import Client
from twikit.x_client_transaction.transaction import ClientTransaction

from src.config import settings, log

# The essential Twitter cookies needed for authentication
REQUIRED_COOKIES = ["auth_token", "ct0"]
_COOKIE_DOMAINS = ("x.com", ".x.com", "twitter.com", ".twitter.com")
_USER_LEGACY_DEFAULTS_WORKAROUND_INSTALLED = False


def _coerce_cookie_name_map(raw_cookies: Any) -> dict[str, str]:
    if isinstance(raw_cookies, dict):
        return {
            str(name): str(value)
            for name, value in raw_cookies.items()
            if name and value is not None
        }

    if isinstance(raw_cookies, list):
        cookie_map: dict[str, str] = {}
        for item in raw_cookies:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            value = item.get("value")
            if not name or value is None:
                continue
            cookie_map[str(name)] = str(value)
        return cookie_map

    raise ValueError(
        "Cookie file must contain either an object or a list of cookie records"
    )


def _iter_cookie_records(raw_cookies: Any) -> Iterable[dict[str, Any]]:
    if isinstance(raw_cookies, dict):
        for name, value in raw_cookies.items():
            if not name or value is None:
                continue
            yield {
                "name": str(name),
                "value": str(value),
                "domain": ".x.com",
                "path": "/",
            }
        return

    if isinstance(raw_cookies, list):
        deduped: dict[tuple[str, str, str], dict[str, Any]] = {}
        for item in raw_cookies:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            value = item.get("value")
            if not name or value is None:
                continue

            domain = str(item.get("domain") or ".x.com")
            path = str(item.get("path") or "/")
            deduped[(str(name), domain, path)] = {
                "name": str(name),
                "value": str(value),
                "domain": domain,
                "path": path,
            }

        yield from deduped.values()
        return

    raise ValueError(
        "Cookie file must contain either an object or a list of cookie records"
    )


def _domain_priority(domain: str | None) -> int:
    domain = (domain or "").lower()
    if domain in _COOKIE_DOMAINS:
        return 3
    if domain.endswith("x.com") or domain.endswith("twitter.com"):
        return 2
    if domain:
        return 1
    return 0


def _select_preferred_cookie(cookies: list[Cookie]) -> Cookie:
    return max(
        enumerate(cookies),
        key=lambda item: (
            _domain_priority(getattr(item[1], "domain", None)),
            getattr(item[1], "path", "") == "/",
            bool(getattr(item[1], "secure", False)),
            item[0],
        ),
    )[1]


def _install_cookie_conflict_workaround(client: object) -> None:
    typed_client = cast(Any, client)
    cookies = typed_client.http.cookies
    if getattr(cookies, "_xnews_cookie_conflict_workaround", False):
        return

    original_get = cookies.get
    warned_names: set[str] = set()

    def safe_get(
        self: httpx.Cookies,
        name: str,
        default: str | None = None,
        domain: str | None = None,
        path: str | None = None,
    ) -> str | None:
        try:
            return original_get(name, default=default, domain=domain, path=path)
        except httpx.CookieConflict:
            matches = [
                cookie
                for cookie in self.jar
                if cookie.name == name
                and (domain is None or cookie.domain == domain)
                and (path is None or cookie.path == path)
            ]
            if not matches:
                return default

            preferred = _select_preferred_cookie(matches)
            for cookie in matches:
                self.jar.clear(cookie.domain, cookie.path, cookie.name)
            self.jar.set_cookie(preferred)
            if name not in warned_names:
                warned_names.add(name)
                log.warning(
                    "Duplicate Twitter cookies detected for %s; using domain=%s path=%s",
                    name,
                    getattr(preferred, "domain", ""),
                    getattr(preferred, "path", ""),
                )
            return str(preferred.value)

    cookies.get = MethodType(safe_get, cookies)
    setattr(cookies, "_xnews_cookie_conflict_workaround", True)

    original_get_cookies = getattr(typed_client, "get_cookies", None)

    def safe_get_cookies(self: Any) -> dict[str, str]:
        try:
            if original_get_cookies is not None:
                return original_get_cookies()
            return dict(self.http.cookies)
        except httpx.CookieConflict:
            normalized: dict[str, Cookie] = {}
            for cookie in self.http.cookies.jar:
                existing = normalized.get(cookie.name)
                if existing is None:
                    normalized[cookie.name] = cookie
                    continue
                preferred = _select_preferred_cookie([existing, cookie])
                normalized[cookie.name] = preferred

            return {name: str(cookie.value) for name, cookie in normalized.items()}

    typed_client.get_cookies = MethodType(safe_get_cookies, typed_client)


def _install_transaction_workaround(client: object) -> None:
    typed_client = cast(Any, client)
    transaction = typed_client.client_transaction
    if getattr(transaction, "_xnews_transaction_workaround", False):
        return

    original_init = transaction.init
    original_generate = transaction.generate_transaction_id

    async def safe_init(
        self: ClientTransaction,
        session: Any,
        headers: dict[str, str],
    ) -> None:
        try:
            await original_init(session, headers)
            setattr(self, "_xnews_transaction_disabled", False)
        except Exception as exc:
            if "KEY_BYTE" not in str(exc):
                raise
            setattr(self, "_xnews_transaction_disabled", True)
            setattr(self, "home_page_response", True)
            log.warning(
                "Twikit transaction init failed (%s); continuing without a transaction id",
                exc,
            )

    def safe_generate(
        self: ClientTransaction,
        method: str,
        path: str,
        response: Any = None,
        key: Any = None,
        animation_key: Any = None,
        time_now: Any = None,
    ) -> str:
        if getattr(self, "_xnews_transaction_disabled", False):
            return ""
        try:
            return original_generate(
                method=method,
                path=path,
                response=response,
                key=key,
                animation_key=animation_key,
                time_now=time_now,
            )
        except Exception as exc:
            if "key" not in str(exc).lower() and "animation" not in str(exc).lower():
                raise
            setattr(self, "_xnews_transaction_disabled", True)
            log.warning(
                "Twikit transaction generation failed (%s); retrying request without a transaction id",
                exc,
            )
            return ""

    transaction.init = MethodType(safe_init, transaction)
    transaction.generate_transaction_id = MethodType(safe_generate, transaction)
    setattr(transaction, "_xnews_transaction_workaround", True)


def _install_user_legacy_defaults_workaround() -> None:
    """Make Twikit user parsing tolerant of sparse timeline user payloads.

    X occasionally omits nested legacy user fields in timeline responses, while
    Twikit's User initializer indexes several of them directly. A single sparse
    user can otherwise fail the whole timeline page with KeyError('urls'),
    KeyError('pinned_tweet_ids_str'), or similar.
    """
    global _USER_LEGACY_DEFAULTS_WORKAROUND_INSTALLED
    if _USER_LEGACY_DEFAULTS_WORKAROUND_INSTALLED:
        return

    from twikit.user import User

    original_init = User.__init__

    def safe_init(self: Any, client: Any, data: dict[str, Any]) -> None:
        legacy = data.setdefault("legacy", {})
        data.setdefault("rest_id", data.get("id", ""))
        data.setdefault("is_blue_verified", False)

        entities = legacy.setdefault("entities", {})
        description_entities = entities.setdefault("description", {})
        description_entities.setdefault("urls", [])
        entities.setdefault("url", {}).setdefault("urls", [])

        defaults: dict[str, Any] = {
            "created_at": "",
            "name": "",
            "screen_name": "",
            "profile_image_url_https": "",
            "profile_banner_url": None,
            "url": None,
            "location": "",
            "description": "",
            "pinned_tweet_ids_str": [],
            "verified": False,
            "possibly_sensitive": False,
            "can_dm": False,
            "can_media_tag": False,
            "want_retweets": False,
            "default_profile": False,
            "default_profile_image": False,
            "has_custom_timelines": False,
            "followers_count": 0,
            "fast_followers_count": 0,
            "normal_followers_count": 0,
            "friends_count": 0,
            "favourites_count": 0,
            "listed_count": 0,
            "media_count": 0,
            "statuses_count": 0,
            "is_translator": False,
            "translator_type": "",
            "withheld_in_countries": [],
            "protected": False,
        }
        for key, value in defaults.items():
            legacy.setdefault(key, value)

        original_init(self, client, data)

    User.__init__ = safe_init
    _USER_LEGACY_DEFAULTS_WORKAROUND_INSTALLED = True


def _load_cookies_into_client(client: object, cookie_path: Path) -> int:
    typed_client = cast(Any, client)
    with cookie_path.open("r", encoding="utf-8") as f:
        raw_cookies = json.load(f)

    records = list(_iter_cookie_records(raw_cookies))
    typed_client.http.cookies.clear()
    for cookie in records:
        typed_client.http.cookies.set(
            cookie["name"],
            cookie["value"],
            domain=cookie["domain"],
            path=cookie["path"],
        )

    return len(records)


def _is_nonfatal_session_error(exc: Exception) -> bool:
    message = str(exc)
    return "KEY_BYTE" in message or (
        "status: 404" in message and '"code":34' in message
    )


def _sanitize_proxy_url(url: str) -> str:
    """Mask userinfo in a proxy URL for safe logging."""
    if not url:
        return "(none)"
    try:
        from urllib.parse import urlparse, urlunparse

        p = urlparse(url)
        if p.username or p.password:
            netloc = f"***@{p.hostname or ''}"
            if p.port:
                netloc += f":{p.port}"
            return urlunparse(p._replace(netloc=netloc))
        return url
    except Exception:
        return "(unparseable)"


async def create_client() -> Client:
    """Create and authenticate a Twikit client.

    Auth priority:
    1. Load saved cookies from cookies.json
    2. Fall back to username/password login (may fail if Twitter changes endpoints)
    3. Raise error with instructions for manual cookie setup

    Hard-fails if neither TWITTER_PROXY_URL nor PROXY_URL is configured — direct
    connections to Twitter are explicitly disallowed.
    """
    from src.twitter import install_request_pacing

    _install_user_legacy_defaults_workaround()

    proxy = settings.resolved_twitter_proxy_url
    if not proxy:
        raise RuntimeError(
            "Twitter proxy is required. Set TWITTER_PROXY_URL or PROXY_URL in .env "
            "(format: http://<user>:<pass>@<host>:<port> or local proxy URL). "
            "All Twitter API calls must route through this proxy."
        )
    log.info(f"Twitter proxy enabled: {_sanitize_proxy_url(proxy)}")
    client = Client("en-US", proxy=proxy)
    _install_transaction_workaround(client)
    client = install_request_pacing(client)
    _install_cookie_conflict_workaround(client)

    cookie_path = settings.cookie_full_path
    cookie_path.parent.mkdir(parents=True, exist_ok=True)

    # --- Method 1: Load saved cookies ---
    if cookie_path.exists():
        try:
            cookie_count = _load_cookies_into_client(client, cookie_path)
            log.info(f"Loaded {cookie_count} cookies from {cookie_path}")
        except Exception as e:
            log.warning(f"Failed to load cookie file: {e}")
        else:
            # Verify session — X may deprecate the verification endpoint,
            # so treat verification failure as non-fatal if cookies loaded OK.
            session_ok = False
            try:
                me = await client.user()
                log.info(f"Restored session for @{me.screen_name}")
                session_ok = True
            except Exception as e:
                if _is_nonfatal_session_error(e):
                    log.warning(
                        f"Session verification endpoint failed ({e}), but existing cookies may still be usable."
                    )
                    return client
                log.warning(f"Session verification failed ({e}). Cookies may be stale.")

            if session_ok:
                return client

            # Cookies stale — try re-login if credentials are available
            if settings.twitter_username and settings.twitter_password:
                log.info("Attempting auto re-login to refresh cookies...")
                fresh = Client("en-US", proxy=proxy)
                _install_transaction_workaround(fresh)
                fresh = install_request_pacing(fresh)
                _install_cookie_conflict_workaround(fresh)
                try:
                    await fresh.login(
                        auth_info_1=settings.twitter_username,
                        auth_info_2=settings.twitter_email or settings.twitter_username,
                        password=settings.twitter_password,
                        cookies_file=str(cookie_path),
                    )
                    me = await fresh.user()
                    log.info(f"Re-login successful — @{me.screen_name}")
                    return fresh
                except Exception as re_err:
                    if _is_nonfatal_session_error(re_err):
                        log.warning(
                            f"Auto re-login verification endpoint failed ({re_err}), keeping the refreshed session."
                        )
                        return fresh
                    log.warning(
                        f"Auto re-login failed ({re_err}), using stale cookies."
                    )

            # No credentials or re-login failed — proceed with stale cookies
            return client

    # --- Method 2: Username/password login ---
    if settings.twitter_username and settings.twitter_password:
        log.info(f"Attempting login as @{settings.twitter_username}...")
        try:
            await client.login(
                auth_info_1=settings.twitter_username,
                auth_info_2=settings.twitter_email or settings.twitter_username,
                password=settings.twitter_password,
                cookies_file=str(cookie_path),
            )
            me = await client.user()
            log.info(f"Logged in as @{me.screen_name} (id={me.id})")
            return client
        except Exception as e:
            log.error(f"Password login failed: {e}")
            log.info(
                "Twitter may have changed their login flow. Use cookie setup instead."
            )

    # --- Neither method worked ---
    raise RuntimeError(
        "\n"
        "========================================\n"
        "  Authentication failed.\n"
        "  Please set up cookies manually:\n"
        "  Run: .venv/bin/python -m src.main setup-cookies\n"
        "========================================"
    )


def print_cookie_setup_guide() -> None:
    """Print step-by-step instructions for extracting Twitter cookies."""
    cookie_path = settings.cookie_full_path

    print(f"""
================================================================================
  Twitter Cookie Setup Guide
================================================================================

STEP 1: Log in to https://x.com in Chrome/Edge

STEP 2: Press F12 -> Application tab -> Cookies -> https://x.com

STEP 3: Find and copy these two values (double-click Value column to copy):

    auth_token    (HttpOnly cookie, ~40 chars hex)
    ct0           (CSRF token, ~160 chars)

STEP 4: Open DevTools -> Console tab, paste this and press Enter:

    copy(JSON.stringify(Object.fromEntries(
      [...document.cookie.split('; ').map(c=>c.split(/=(.*)/).slice(0,2)),
       ['auth_token','PASTE_AUTH_TOKEN_HERE']
      ]),null,2))

    OR simply create {cookie_path} with:

    {{
      "auth_token": "paste_value_here",
      "ct0": "paste_value_here"
    }}

    (These two cookies are the minimum required)

STEP 5: Verify:

    .venv/bin/python -m src.main login

Cookies typically last months. If they expire, repeat this process.
================================================================================
""")


def validate_cookie_file() -> bool:
    """Check if the cookie file exists and has required cookies."""
    cookie_path = settings.cookie_full_path
    if not cookie_path.exists():
        print(f"Cookie file not found: {cookie_path}")
        return False

    try:
        with open(cookie_path, "r", encoding="utf-8") as f:
            cookies = _coerce_cookie_name_map(json.load(f))
    except (json.JSONDecodeError, OSError) as e:
        print(f"Failed to read cookie file: {e}")
        return False
    except ValueError as e:
        print(f"Unsupported cookie file format: {e}")
        return False

    missing = [k for k in REQUIRED_COOKIES if k not in cookies or not cookies[k]]
    if missing:
        print(f"Missing required cookies: {missing}")
        print("Please re-extract cookies from your browser.")
        return False

    print(f"Cookie file OK: {len(cookies)} cookies loaded")
    print(f"  auth_token: {cookies['auth_token'][:8]}...{cookies['auth_token'][-4:]}")
    print(f"  ct0: {cookies['ct0'][:8]}...{cookies['ct0'][-4:]}")
    return True


# --- Brave browser paths by platform ---
_BRAVE_PATHS: dict[str, dict[str, str]] = {
    "Darwin": {
        "executable": ("/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
        "user_data": ("~/Library/Application Support/BraveSoftware/Brave-Browser"),
    },
    "Linux": {
        "executable": "/usr/bin/brave-browser",
        "user_data": "~/.config/BraveSoftware/Brave-Browser",
    },
}


def _find_brave() -> tuple[Path, Path]:
    """Locate Brave executable and user data directory.

    Returns:
        (executable_path, user_data_dir)

    Raises:
        RuntimeError: if Brave is not found on this platform.
    """
    system = platform.system()
    paths = _BRAVE_PATHS.get(system)
    if not paths:
        raise RuntimeError(
            f"Automated cookie extraction is not supported on {system}.\n"
            "Please use the manual setup: .venv/bin/python -m src.main setup-cookies --manual"
        )

    exe = Path(paths["executable"]).expanduser()
    data_dir = Path(paths["user_data"]).expanduser()

    if not exe.exists():
        raise RuntimeError(
            f"Brave browser not found at: {exe}\n"
            "Please install Brave browser first: https://brave.com"
        )

    if not data_dir.exists():
        raise RuntimeError(
            f"Brave profile directory not found: {data_dir}\n"
            "Have you launched Brave at least once?"
        )

    return exe, data_dir


def _is_brave_running() -> bool:
    """Check if Brave browser is currently running."""
    try:
        result = subprocess.run(
            ["pgrep", "-f", "Brave Browser"],
            capture_output=True,
            text=True,
        )
        return result.returncode == 0
    except FileNotFoundError:
        return False  # pgrep not available, assume not running


def _ensure_playwright_available() -> Any:
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        raise ImportError(
            "Playwright is required for browser-based Twitter automation.\n"
            "Install with:\n"
            "  pip install playwright"
        )
    return async_playwright


@asynccontextmanager
async def launch_brave_context(
    *,
    headless: bool = False,
) -> AsyncIterator[Any]:
    async_playwright = _ensure_playwright_available()
    exe, data_dir = _find_brave()

    if _is_brave_running():
        raise RuntimeError("Brave browser is running. Close it first.")

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(data_dir),
            executable_path=str(exe),
            headless=headless,
            args=["--no-first-run"],
        )
        try:
            yield context
        finally:
            await context.close()


async def extract_cookies_with_brave() -> None:
    """Extract Twitter cookies automatically using Brave browser.

    Launches Brave with the user's existing profile so they are
    already logged in to x.com. Extracts auth_token + ct0 via
    Playwright and saves them to the cookie file.

    Requires: pip install playwright
    """
    _ensure_playwright_available()

    if _is_brave_running():
        print(
            "\n"
            "  Brave browser is currently running.\n"
            "  Please close ALL Brave windows first, then try again.\n"
            "  (Playwright needs exclusive access to your browser profile)\n"
        )
        raise RuntimeError("Brave browser is running. Close it first.")

    cookie_path = settings.cookie_full_path
    cookie_path.parent.mkdir(parents=True, exist_ok=True)

    print()
    print("  Launching Brave to extract Twitter cookies...")
    print("  (Using your existing profile — you should already be logged in)")
    print()

    async with launch_brave_context(headless=False) as context:
        try:
            page = context.pages[0] if context.pages else await context.new_page()

            print("  Navigating to x.com...")
            await page.goto(
                "https://x.com/home",
                wait_until="networkidle",
                timeout=30_000,
            )

            # Check if already logged in
            cookies = await context.cookies(["https://x.com", "https://twitter.com"])
            cookie_dict = {
                name: value
                for c in cookies
                if (name := c.get("name")) and (value := c.get("value"))
            }

            if "auth_token" not in cookie_dict:
                print()
                print("  Not logged in yet.")
                print("  Please log in to Twitter in the browser window.")
                print("  Waiting for login (up to 2 minutes)...")
                print()

                for _ in range(120):
                    await asyncio.sleep(1)
                    cookies = await context.cookies(
                        ["https://x.com", "https://twitter.com"]
                    )
                    cookie_dict = {
                        name: value
                        for c in cookies
                        if (name := c.get("name")) and (value := c.get("value"))
                    }
                    if "auth_token" in cookie_dict:
                        break
                else:
                    raise RuntimeError("Timed out waiting for login. Please try again.")

            # Verify required cookies
            missing = [k for k in REQUIRED_COOKIES if k not in cookie_dict]
            if missing:
                raise RuntimeError(f"Missing required cookies after login: {missing}")

            # Save all Twitter cookies
            with open(cookie_path, "w", encoding="utf-8") as f:
                json.dump(cookie_dict, f, indent=2)

            auth_preview = cookie_dict["auth_token"]
            ct0_preview = cookie_dict["ct0"]
            print()
            print(f"  Cookies saved to {cookie_path}")
            print(f"  auth_token: {auth_preview[:8]}...{auth_preview[-4:]}")
            print(f"  ct0:        {ct0_preview[:8]}...{ct0_preview[-4:]}")
            print(f"  Total cookies: {len(cookie_dict)}")
            print()
            print("  Run '.venv/bin/python -m src.main login' to verify.")
            print()

        finally:
            pass
