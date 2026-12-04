"""Offline tests for conservative NBA pregame market matching."""
import datetime as dt,unittest
from nba_experimental_forecasts import code,ticker_for,exact_winner
class NBAContractTests(unittest.TestCase):
    def test_exact_known_ticker(self):
        tip=dt.datetime(2026,11,8,23,tzinfo=dt.timezone.utc)
        self.assertEqual(ticker_for(tip,"LAL","DET","DET"),"KXNBAGAME-26NOV08LALDET-DET")
    def test_no_fuzzy_or_prop_matching(self):
        t="KXNBAGAME-26NOV08LALDET-DET"
        team={"location":"Detroit","displayName":"Detroit Pistons"}
        self.assertTrue(exact_winner({"ticker":t,"status":"active","title":"Detroit wins"},t,team))
        self.assertFalse(exact_winner({"ticker":t,"status":"active","title":"Detroit wins by 4.5"},t+"X",team))
        self.assertFalse(exact_winner({"ticker":t,"status":"closed","title":"Detroit wins"},t,team))
        self.assertFalse(exact_winner({"ticker":t,"status":"active","title":"Los Angeles wins"},t,team))
    def test_aliases(self):
        self.assertEqual(code("NY"),"NYK")
        self.assertEqual(code("SA"),"SAS")
if __name__=="__main__":unittest.main()
