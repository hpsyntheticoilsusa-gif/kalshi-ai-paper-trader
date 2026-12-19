import datetime as dt
import unittest
from paper_engine import pregame_confirmed,options_for,sport_key

class PregameGate(unittest.TestCase):
    def setUp(self):
        self.start=dt.datetime(2026,12,20,21,tzinfo=dt.timezone.utc)
        self.now=self.start-dt.timedelta(hours=2)
        self.ticker="KXNFLGAME-26DEC20DENLV-DEN"
        self.reason="EXPERIMENTAL ONLY; espn_event_id=123; event_start_utc="+self.start.isoformat()+";"
        self.data={"header":{"id":"123","competitions":[{"date":self.start.isoformat(),"status":{"type":{"name":"STATUS_SCHEDULED"}},"competitors":[{"homeAway":"home","team":{"abbreviation":"LV"}},{"homeAway":"away","team":{"abbreviation":"DEN"}}]}]}}
    def check(self,reason=None,now=None,ticker=None):
        return pregame_confirmed(ticker or self.ticker,reason or self.reason,self.now-dt.timedelta(minutes=1),now or self.now,lambda url:self.data)
    def test_exact_pregame(self):self.assertTrue(self.check())
    def test_missing_schedule_metadata(self):self.assertFalse(self.check("no event"))
    def test_game_already_started(self):self.assertFalse(self.check(now=self.start))
    def test_live_status(self):
        self.data["header"]["competitions"][0]["status"]["type"]["name"]="STATUS_IN_PROGRESS"
        self.assertFalse(self.check())
    def test_changed_start(self):
        self.data["header"]["competitions"][0]["date"]=(self.start+dt.timedelta(hours=1)).isoformat()
        self.assertFalse(self.check())
    def test_wrong_contract(self):self.assertFalse(self.check(ticker="KXNFLGAME-26DEC20DENLV-NYG"))
    def test_lower_bound_not_inverted(self):self.assertEqual(options_for(self.ticker,.42,60,30,"EXPERIMENTAL ESPN FPI"),[("yes",.42,60)])
    def test_grouped_opposite_side(self):self.assertEqual(sport_key(self.ticker),sport_key("KXNFLGAME-26DEC20DENLV-LV"))
if __name__=="__main__":unittest.main()
