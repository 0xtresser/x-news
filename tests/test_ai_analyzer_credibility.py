"""Tests for low-credibility airdrop/scam filtering."""

from __future__ import annotations

import unittest

from src.ai_analyzer import (
    apply_low_credibility_guard,
    is_low_credibility_airdrop_claim,
)


class LowCredibilityAirdropTests(unittest.TestCase):
    def test_airdrop_checker_with_low_views_and_external_link_is_suspicious(self) -> None:
        tweet = {
            "id": "1",
            "text": (
                "$GWEI airdrop is LIVE. Eligibility checker: "
                "https://eth-gasfundation.org/token"
            ),
            "views": 46,
            "likes": 40,
            "retweets": 11,
            "replies": 0,
        }

        self.assertTrue(is_low_credibility_airdrop_claim(tweet))

    def test_non_airdrop_news_is_not_filtered(self) -> None:
        tweet = {
            "id": "2",
            "text": "OpenAI released a new model with improved coding performance.",
            "views": 200,
            "likes": 3,
            "retweets": 1,
            "replies": 0,
        }

        self.assertFalse(is_low_credibility_airdrop_claim(tweet))

    def test_guard_downgrades_suspicious_claim_to_noise(self) -> None:
        tweets_by_id = {
            "1": {
                "id": "1",
                "text": (
                    "that ETH you spent on gas fees? $GWEI airdrop is LIVE "
                    "https://eth-gasfundation.org/token"
                ),
                "views": 46,
                "likes": 40,
                "retweets": 11,
                "replies": 0,
            }
        }
        analyses = [
            {
                "tweet_id": "1",
                "category": "investment_opportunity",
                "importance": 8,
                "info_value": 7,
                "invest_value": 7,
                "summary": "GWEI 空投开放领取。",
            }
        ]

        guarded = apply_low_credibility_guard(analyses, tweets_by_id)

        self.assertEqual(guarded[0]["category"], "noise")
        self.assertLessEqual(guarded[0]["importance"], 2)
        self.assertLessEqual(guarded[0]["info_value"], 2)
        self.assertLessEqual(guarded[0]["invest_value"], 2)
        self.assertIsNone(guarded[0]["summary"])


if __name__ == "__main__":
    unittest.main()
