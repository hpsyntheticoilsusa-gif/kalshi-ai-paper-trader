"""Offline safety regression tests for experimental NFL paper research."""
import datetime as dt
import unittest
from nfl_experimental_forecasts import (
    american_probability, build_ticker, one_side_projection, projected, odds_pair
)

class NflExperimentalForecastTests(unittest.TestCase):
    def test_exact_event_ticker(self):
        kick = dt.datetime(2026,11,29,21,25,tzinfo=dt.timezone.utc)
        self.assertEqual(build_ticker(kick, "SEA", "SF", "SF"), "KXNFLGAME-26NOV29SEASF-SF")
        self.assertEqual(build_ticker(kick, "WSH", "ARI", "WSH"), "KXNFLGAME-26NOV29WASARI-WAS")

    def test_no_vig_bookmaker(self):
        o = odds_pair({"odds":[{"provider":{"name":"Example"},
             "homeTeamOdds":{"moneyLine":-120}, "awayTeamOdds":{"moneyLine":110}}]})
        self.assertIsNotNone(o)
        self.assertAlmostEqual(o["home"]+o["away"],1)
        self.assertGreater(o["home"],o["away"])

    def test_projection_normalization(self):
        p=projected({"predictor":{"homeTeam":{"gameProjection":"62.3"},
                                  "awayTeam":{"gameProjection":"37.7"}}})
        self.assertAlmostEqual(p["home"],0.623)

    def test_requires_independent_agreement(self):
        candidate, reason=one_side_projection(.70,.53,40,20)
        self.assertIsNone(candidate)
        self.assertEqual(reason,"model_book_disagree")

    def test_requires_real_ask_depth(self):
        candidate,reason=one_side_projection(.72,.70,48,0)
        self.assertIsNone(candidate)
        self.assertEqual(reason,"no_price_or_depth")

    def test_requires_eight_cent_net_edge(self):
        candidate,reason=one_side_projection(.64,.63,55,10)
        self.assertIsNone(candidate)
        self.assertEqual(reason,"insufficient_edge")

    def test_documented_experimental_candidate(self):
        candidate,reason=one_side_projection(.75,.73,60,5)
        self.assertIsNone(reason)
        self.assertAlmostEqual(candidate["probability"],.73)
        self.assertAlmostEqual(candidate["estimated_net_edge_cents"],10)

if __name__=="__main__":
    unittest.main()
