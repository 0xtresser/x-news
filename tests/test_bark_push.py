"""Tests for Bark push (demand 003 #2): payload, threshold, dedup."""

from __future__ import annotations

import asyncio
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


# ---------------------------------------------------------------------------
# resolve_level: threshold boundaries
# ---------------------------------------------------------------------------


class ResolveLevelTests(unittest.TestCase):
    def setUp(self) -> None:
        # Patch settings for the duration of each test
        from src import bark_push

        self.bark_push = bark_push
        self._patches = [
            patch.object(bark_push.settings, "bark_push_threshold_passive", 6.0),
            patch.object(bark_push.settings, "bark_push_threshold_active", 8.0),
            patch.object(bark_push.settings, "bark_push_threshold_critical", None),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self) -> None:
        for p in self._patches:
            p.stop()

    def test_below_passive_is_none(self) -> None:
        self.assertIsNone(self.bark_push.resolve_level(5.9))
        self.assertIsNone(self.bark_push.resolve_level(0.0))

    def test_at_passive_is_passive(self) -> None:
        self.assertEqual(
            self.bark_push.resolve_level(6.0), self.bark_push.LEVEL_PASSIVE
        )
        self.assertEqual(
            self.bark_push.resolve_level(7.9), self.bark_push.LEVEL_PASSIVE
        )

    def test_at_active_threshold_is_active(self) -> None:
        self.assertEqual(
            self.bark_push.resolve_level(8.0), self.bark_push.LEVEL_ACTIVE
        )
        self.assertEqual(
            self.bark_push.resolve_level(10.0), self.bark_push.LEVEL_ACTIVE
        )


# ---------------------------------------------------------------------------
# push payload shape per level
# ---------------------------------------------------------------------------


class PushPayloadTests(unittest.TestCase):
    def test_active_payload_uses_silent_sound(self) -> None:
        from src import bark_push

        with patch.object(bark_push, "_post_bark", new=AsyncMock(return_value=True)) as m:
            asyncio.run(
                bark_push.push(
                    level=bark_push.LEVEL_ACTIVE,
                    title="t",
                    body="b",
                    group="g",
                    url="https://example.com",
                )
            )
        payload = m.call_args.args[0]
        self.assertEqual(payload["level"], "active")
        self.assertNotIn("call", payload)
        self.assertNotIn("volume", payload)
        self.assertEqual(payload["sound"], "silence")
        self.assertEqual(payload["title"], "t")
        self.assertEqual(payload["body"], "b")
        self.assertEqual(payload["group"], "g")
        self.assertEqual(payload["url"], "https://example.com")

    def test_passive_payload_minimal(self) -> None:
        from src import bark_push

        with patch.object(bark_push, "_post_bark", new=AsyncMock(return_value=True)) as m:
            asyncio.run(
                bark_push.push(
                    level=bark_push.LEVEL_PASSIVE,
                    title="t",
                    body="b",
                    group="g",
                )
            )
        payload = m.call_args.args[0]
        self.assertEqual(payload["level"], "passive")
        self.assertNotIn("call", payload)
        self.assertNotIn("volume", payload)
        self.assertEqual(payload["sound"], "silence")
        self.assertNotIn("url", payload)
        self.assertNotIn("subtitle", payload)

    def test_event_payload_matches_web_event_fields(self) -> None:
        from src import bark_push

        event = SimpleNamespace(
            event_name="BTC ETF 流入增加",
            domain="crypto",
            effective_hotness=7.2,
            base_hotness=7.8,
            invest_relevance=8.1,
            summary="多家机构 ETF 流入增加，市场风险偏好回升。",
            action_hint="关注 BTC 与相关矿企表现。",
            tweets=[
                SimpleNamespace(
                    id="1",
                    author="alice",
                    likes=100,
                    retweets=20,
                    url="https://x.com/alice/status/1",
                ),
                SimpleNamespace(
                    id="2",
                    author="bob",
                    likes=50,
                    retweets=5,
                    url="https://x.com/bob/status/2",
                ),
            ],
        )

        payload = bark_push._build_event_push_payload(event)
        self.assertIn("BTC ETF 流入增加", payload["title"])
        self.assertIn("分析：多家机构 ETF 流入增加", payload["body"])
        self.assertIn("建议：关注 BTC", payload["body"])
        self.assertIn("热度 7.2", payload["body"])
        self.assertIn("原始 7.8", payload["body"])
        self.assertIn("投资 8.1", payload["body"])
        self.assertIn("推文 2 条", payload["body"])
        self.assertIn("点赞 150", payload["body"])
        self.assertIn("转发 25", payload["body"])
        self.assertIn("@alice", payload["body"])
        self.assertIn("https://x.com/alice/status/1", payload["body"])

    def test_event_group_uses_ai_crypto_all(self) -> None:
        from src import bark_push

        self.assertEqual(
            bark_push.resolve_event_group(
                SimpleNamespace(
                    domain="crypto",
                    event_name="BTC ETF 流入增加",
                    summary="",
                    action_hint="",
                )
            ),
            "crypto",
        )
        self.assertEqual(
            bark_push.resolve_event_group(
                SimpleNamespace(
                    domain="tech",
                    event_name="OpenAI 发布新模型",
                    summary="LLM 能力提升",
                    action_hint="",
                )
            ),
            "ai",
        )
        self.assertEqual(
            bark_push.resolve_event_group(
                SimpleNamespace(
                    domain="finance",
                    event_name="美联储利率会议",
                    summary="市场等待指引",
                    action_hint="",
                )
            ),
            "all",
        )


# ---------------------------------------------------------------------------
# maybe_push_notifications: disabled / missing key short-circuits
# ---------------------------------------------------------------------------


class MaybePushNotificationsGuardTests(unittest.TestCase):
    def test_disabled_returns_zero_counts_without_db_access(self) -> None:
        from src import bark_push

        with patch.object(bark_push.settings, "bark_push_enabled", False):
            counts = asyncio.run(
                bark_push.maybe_push_notifications(datetime.now(timezone.utc))
            )
        self.assertEqual(
            counts, {"tweets_pushed": 0, "events_pushed": 0, "skipped": 0}
        )

    def test_enabled_without_key_short_circuits(self) -> None:
        from src import bark_push

        with patch.object(bark_push.settings, "bark_push_enabled", True), patch.object(
            bark_push.settings, "bark_key", ""
        ):
            counts = asyncio.run(
                bark_push.maybe_push_notifications(datetime.now(timezone.utc))
            )
        self.assertEqual(counts["tweets_pushed"], 0)
        self.assertEqual(counts["events_pushed"], 0)

    def test_pushes_events_only_in_score_descending_order(self) -> None:
        from src import bark_push

        class FakeSession:
            def close(self) -> None:
                pass

        low = SimpleNamespace(id=1, effective_hotness=6.1)
        high = SimpleNamespace(id=2, effective_hotness=9.0)
        pushed_ids: list[int] = []

        async def fake_push_event(event, level):
            pushed_ids.append(event.id)
            return True

        with patch.object(bark_push.settings, "bark_push_enabled", True), patch.object(
            bark_push.settings, "bark_key", "key"
        ), patch.object(
            bark_push, "get_session_factory", return_value=lambda: FakeSession()
        ), patch.object(
            bark_push.crud, "get_analyses_after"
        ) as get_analyses, patch.object(
            bark_push.crud, "get_events_updated_after", return_value=[low, high]
        ), patch.object(
            bark_push.crud, "was_pushed_at_level", return_value=False
        ), patch.object(
            bark_push.crud, "record_push"
        ), patch.object(
            bark_push, "_push_event", side_effect=fake_push_event
        ):
            counts = asyncio.run(
                bark_push.maybe_push_notifications(datetime.now(timezone.utc))
            )

        get_analyses.assert_not_called()
        self.assertEqual(pushed_ids, [2, 1])
        self.assertEqual(counts["tweets_pushed"], 0)
        self.assertEqual(counts["events_pushed"], 2)


# ---------------------------------------------------------------------------
# Dedup: in-memory SQLite, exercise crud helpers + unique index semantics
# ---------------------------------------------------------------------------


class PushHistoryDedupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from src.db.models import Base

        cls.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=cls.engine)
        cls.SessionLocal = sessionmaker(bind=cls.engine)

    def setUp(self) -> None:
        # Each test gets a fresh session and rolls back at teardown.
        self.db = self.SessionLocal()

    def tearDown(self) -> None:
        # Wipe rows so tests are independent.
        from src.db.models import PushHistory

        self.db.query(PushHistory).delete()
        self.db.commit()
        self.db.close()

    def test_record_push_idempotent_on_same_subject_level(self) -> None:
        from src.db import crud

        p1 = crud.record_push(self.db, "tweet", "12345", level=2, score_at_push=6.5)
        p2 = crud.record_push(self.db, "tweet", "12345", level=2, score_at_push=7.0)
        self.assertEqual(p1.id, p2.id)
        self.assertTrue(crud.was_pushed_at_level(self.db, "tweet", "12345", level=2))
        self.assertFalse(crud.was_pushed_at_level(self.db, "tweet", "12345", level=1))

    def test_passive_to_active_upgrade_is_separate_row(self) -> None:
        from src.db import crud
        from src.db.models import PushHistory

        crud.record_push(self.db, "event", "42", level=2, score_at_push=6.5)
        crud.record_push(self.db, "event", "42", level=1, score_at_push=8.5)
        self.assertTrue(crud.was_pushed_at_level(self.db, "event", "42", level=1))
        self.assertTrue(crud.was_pushed_at_level(self.db, "event", "42", level=2))
        rows = (
            self.db.query(PushHistory)
            .filter_by(subject_type="event", subject_id="42")
            .count()
        )
        self.assertEqual(rows, 2)


if __name__ == "__main__":
    unittest.main()
