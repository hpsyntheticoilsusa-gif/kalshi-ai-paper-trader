import datetime as dt, unittest
from unittest.mock import patch
from market_breadth import run, select_series, normalize, research_queue, catalog_map
NOW=dt.datetime(2026,12,31,tzinfo=dt.timezone.utc)
def raw(s, suffix="A"):
    return dict(ticker=s+"-E-"+suffix,event_ticker=s+"-E",title="Market",
        yes_ask_dollars=".50",yes_bid_dollars=".49",no_ask_dollars=".51",
        volume_24h_fp="1000",close_time="2027-01-01T00:00:00Z")
class BreadthTests(unittest.TestCase):
    def test_category_balance(self):
        cats={**{f"S{i}":{"category":"Sports"} for i in range(100)},"FIN":{"category":"Financials"},"ENT":{"category":"Entertainment"}}
        picks=select_series(cats,[],0,3)
        self.assertIn("FIN",picks);self.assertIn("ENT",picks)
        self.assertNotEqual(select_series(cats,[],0,3),select_series(cats,[],1,3))
    def test_normalize_invalid(self):
        r=raw("S")
        self.assertIsNotNone(normalize(r))
        self.assertIsNone(normalize(dict(r,yes_bid_dollars=".10")))
        self.assertIsNone(normalize(dict(r,volume_24h_fp="NaN")))
        self.assertIsNone(normalize(dict(r,volume_24h_fp="1")))
    @patch("market_breadth.time.sleep")
    def test_targeted_discovery_and_dedupe(self,sleep):
        r=normalize(raw("S"))
        def fetch(url,params):
            if url=="/series":
                return {"series":[{"ticker":"S","category":"Sports"},{"ticker":"F","category":"Financials"}]}
            s=params["series_ticker"]
            return {"markets":[raw(s),raw(s),raw("WRONG")],"cursor":"next" if s=="F" else ""}
        report=run([r],{"fetched":120000,"more_pages_possible":True},fetch,NOW)
        self.assertEqual(report["additional_screened"],1)
        self.assertEqual(report["screened_by_category"],{"Sports":1,"Financials":1})
        self.assertTrue(report["base_discovery_incomplete"])
        self.assertTrue(any(x["status"]=="PARTIAL" for x in report["targeted_series"]))
        self.assertEqual(report["research_queue"]["Financials"][0]["status"],"RESEARCH_QUEUE_ONLY")
        self.assertIsNone(report["research_queue"]["Financials"][0]["probability"])
    def test_catalog_error_does_not_stop_base_scan(self):
        def fail(*args):raise TimeoutError("test")
        report=run([normalize(raw("S"))],{},fail,NOW)
        self.assertEqual(report["catalog_status"],"UNAVAILABLE")
        self.assertEqual(report["screened_by_category"],{"Unclassified":1})
        self.assertEqual(report["targeted_series_attempted"],0)
    def test_queue_dedupes_series_and_excludes_closed(self):
        rows=[normalize(raw("S","A")),normalize(raw("S","B")),normalize(dict(raw("F"),close_time="2026-12-30T00:00:00Z"))]
        q=research_queue(rows,{"S":{"category":"Sports"},"F":{"category":"Finance"}},NOW)
        self.assertEqual(len(q["Sports"]),1)
        self.assertNotIn("Finance",q)
if __name__=="__main__":unittest.main()
