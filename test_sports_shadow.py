import datetime as dt
import unittest
from sports_shadow import ARMS, eligible, record, settle, summarize

NOW=dt.datetime(2026,12,31,17,tzinfo=dt.timezone.utc)
P="KXNBAGAME"
def report():
    stamp=NOW.isoformat(); start=(NOW+dt.timedelta(hours=2)).isoformat()
    def row(s, team, p,b,a,decision="model_book_disagree"):
        return {"ticker":P+"-26DEC31DENMIN-"+team,"espn_game_id":"123","side":s,
            "event_start_utc":start,"ESPN_FPI":p,"bookmaker_no_vig":b,
            "bookmaker_provider":"Example Book","yes_ask_cents":a,"observed_ask_size":10,"decision":decision}
    return {"generated_utc":stamp,"audited":[row("home","MIN",.64,.46,46),row("away","DEN",.36,.54,55)]}

class ShadowTest(unittest.TestCase):
    def test_disagreement_is_observed_separately(self):
        rows=record({P:report()},[],NOW)
        picks={x["strategy"]:x for x in rows}
        self.assertEqual(len(rows),len(ARMS))
        self.assertEqual(picks["BOOK_FAVORITE_CONTROL"]["ticker"].split("-")[-1],"DEN")
        self.assertEqual(picks["MODEL_NET_0"]["ticker"].split("-")[-1],"MIN")
        self.assertEqual(picks["MODEL_NET_2"]["status"],"OPEN")
        self.assertEqual(picks["STRICT_NET_8"]["status"],"PASS")
        self.assertEqual(record({P:report()},rows,NOW),rows)
    def test_reject_stale_future_and_started(self):
        r=report(); r["generated_utc"]=(NOW-dt.timedelta(minutes=16)).isoformat()
        self.assertFalse(eligible(r,P,NOW))
        r["generated_utc"]=(NOW+dt.timedelta(seconds=1)).isoformat()
        self.assertFalse(eligible(r,P,NOW))
        r=report()
        for x in r["audited"]: x["event_start_utc"]=NOW.isoformat()
        self.assertFalse(eligible(r,P,NOW))
    def test_reject_bad_game_mapping_incomplete_quote(self):
        r=report();r["audited"][1]["ticker"]=P+"-26DEC31SASCHA-DEN"
        self.assertFalse(eligible(r,P,NOW))
        r=report();r["audited"][0]["observed_ask_size"]=0
        self.assertFalse(eligible(r,P,NOW))
    def test_settle_exact_ticker_only_and_after_event(self):
        rows=record({P:report()},[],NOW)
        settle(rows,NOW,lambda t:self.fail("premature outcome query"))
        future=NOW+dt.timedelta(hours=6)
        settle(rows,future,lambda t:{"ticker":"wrong","status":"finalized","result":"yes"})
        self.assertEqual(sum(x["status"]=="OPEN" for x in rows),3)
        settle(rows,future,lambda t:{"ticker":t,"status":"finalized","result":"yes" if t.endswith("MIN") else "no"})
        s=summarize(rows,future)["arms"]
        self.assertEqual(s["MODEL_NET_0"]["pnl_cents"],51)
        self.assertEqual(s["BOOK_FAVORITE_CONTROL"]["pnl_cents"],-58)
        self.assertEqual(s["STRICT_NET_8"]["settled"],0)
        self.assertIsNone(s["STRICT_NET_8"]["roi"])
if __name__=="__main__":
    unittest.main()
