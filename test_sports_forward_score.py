import datetime as dt
import unittest
from sports_forward_score import representative,resolve,calculate
UTC=dt.timezone.utc
START=dt.datetime(2026,12,20,18,tzinfo=UTC)
NOW=START+dt.timedelta(hours=4)
def row(ticker="KXNFLGAME-26DEC20DENLV-DEN",p=".7",b=".65",eid="123",offset=-2):
    return dict(ticker=ticker,espn_game_id=eid,event_start_utc=START.isoformat(),observed_utc=(START+dt.timedelta(hours=offset)).isoformat(),espn_probability=p,book_probability=b)
class ForwardTests(unittest.TestCase):
    def test_one_representative_per_game(self):
        other=row("KXNFLGAME-26DEC20DENLV-LV",p=".3",b=".35",offset=-3)
        reps=representative([row(),other])
        self.assertEqual(len(reps),1)
        self.assertEqual(reps[0]["ticker"],other["ticker"])
    def test_late_nonfinite_rejected(self):
        self.assertEqual(representative([row(offset=1),row(p="nan"),row(b="0")]),[])
    def test_pre_event_no_api_call(self):
        self.assertEqual(resolve(representative([row()]),[],START,lambda t:self.fail("not due")),[])
    def test_finalized_exact_ticker_only(self):
        reps=representative([row()])
        out=resolve(reps,[],NOW,lambda t:{"ticker":t,"status":"finalized","result":"yes"})
        self.assertEqual(out[0]["result"],"yes")
        self.assertEqual(resolve(reps,out,NOW,lambda t:self.fail("already final")),out)
        report=calculate(reps,out)["NFL"]
        self.assertEqual(report["finalized_games"],1)
        self.assertAlmostEqual(report["espn_brier"],.09)
        self.assertAlmostEqual(report["book_brier"],.1225)
        self.assertFalse(report["minimum_30_game_preliminary_sample"])
    def test_pending_and_mismatch_not_scored(self):
        reps=representative([row()])
        for m in ({"ticker":row()["ticker"],"status":"active","result":"yes"},{"ticker":"wrong","status":"finalized","result":"yes"}):
            out=resolve(reps,[],NOW,lambda t:m)
            self.assertEqual(calculate(reps,out)["NFL"]["finalized_games"],0)
    def test_league_separation(self):
        reps=representative([row(),row("KXNBAGAME-26DEC20LALDEN-DEN",eid="123")])
        self.assertEqual(len(reps),2)
        self.assertEqual(calculate(reps,[])["NBA"]["unique_games"],1)
if __name__=="__main__":unittest.main()
