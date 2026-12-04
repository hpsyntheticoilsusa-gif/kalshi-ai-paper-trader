"""Offline accounting tests for performance tiering and drawdown."""
import unittest
from paper_performance import score
class PerformanceTests(unittest.TestCase):
    def test_tiers_and_realized_drawdown(self):
        rows=[
          {"ticker":"A","source":"EXPERIMENTAL example","status":"SETTLED","side":"yes","result":"yes","forecast_probability":".7","net_pnl_cents":"50","estimated_fees_cents":"3","market_close":"2026-01-01"},
          {"ticker":"B","source":"EXPERIMENTAL example","status":"SETTLED","side":"yes","result":"no","forecast_probability":".65","net_pnl_cents":"-80","estimated_fees_cents":"3","market_close":"2026-01-02"},
          {"ticker":"C","source":"EXPLORATORY_BASELINE","status":"OPEN","side":"no","result":"","forecast_probability":".51","net_pnl_cents":"","estimated_fees_cents":"3","market_close":"2026-01-03"}
        ]
        out=score(rows)
        self.assertEqual(out["experimental"]["settled"],2)
        self.assertEqual(out["experimental"]["wins"],1)
        self.assertEqual(out["experimental"]["realized_net_pnl_dollars"],-.3)
        self.assertEqual(out["experimental"]["realized_sequence_max_drawdown_dollars"],.8)
        self.assertEqual(out["exploratory_baseline"]["open"],1)
        self.assertEqual(out["validated"]["entries"],0)
if __name__=="__main__":unittest.main()
