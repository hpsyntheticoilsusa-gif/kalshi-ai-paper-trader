"""Pure accounting invariants for browser paper-trading semantics."""
import unittest

START=100000
def cost(price,qty,fee):return round(price*qty+fee)
def payout(side,result,qty):
    return 100*qty if result in ("yes","no") and side==result else 0
def cash(trades):
    return START-sum(cost(t["price"],t["qty"],t["fee"])-payout(t["side"],t.get("result"),t["qty"]) for t in trades)
def settle_once(t,result):
    if t.get("result") in ("yes","no"):return t
    if result not in ("yes","no"):return t
    return {**t,"result":result}
class PaperAccountingTests(unittest.TestCase):
    def test_losing_position(self):
        trade=dict(price=55,qty=1,fee=2,side="yes")
        self.assertEqual(cash([trade]),99943)
        settled=settle_once(trade,"no")
        self.assertEqual(cash([settled]),99943)
        self.assertEqual(payout("yes","no",1),0)
    def test_winning_position_and_double_settlement(self):
        trade=dict(price=55,qty=1,fee=2,side="yes")
        win=settle_once(trade,"yes")
        self.assertEqual(cash([win]),100043)
        self.assertEqual(settle_once(win,"yes"),win)
        self.assertEqual(settle_once(win,"no"),win)
    def test_unknown_or_open_never_paid(self):
        trade=dict(price=20,qty=2,fee=3,side="no")
        self.assertEqual(settle_once(trade,None),trade)
        self.assertEqual(cash([trade]),99957)
    def test_mixed_positions(self):
        a=settle_once(dict(price=55,qty=1,fee=2,side="yes"),"no")
        b=settle_once(dict(price=30,qty=2,fee=3,side="no"),"no")
        self.assertEqual(cash([a,b]),100080)
class RepositoryPaperEngineTests(unittest.TestCase):
    def test_size_respects_depth_budget_and_exposure(self):
        import paper_engine as p
        self.assertEqual(p.quantity_for(47,100,100000,0),10)
        self.assertEqual(p.quantity_for(47,2,100000,0),2)
        self.assertEqual(p.quantity_for(47,100,49,0),0)
        self.assertEqual(p.quantity_for(47,100,100000,9999),0)
    def test_missing_no_ask_depth_uses_matching_yes_bid(self):
        import paper_engine as p
        m=dict(market_type="binary",no_ask_dollars="0.1800",yes_bid_dollars="0.8200",yes_bid_size_fp="18.42")
        self.assertEqual(p.ask_depth(m,"no",18),18.42)
        self.assertEqual(p.quantity_for(18,p.ask_depth(m,"no",18),100084,0),18)
        self.assertEqual(p.ask_depth(m,"no",19),0)
        self.assertEqual(p.ask_depth({**m,"no_ask_size_fp":"0.00"},"no",18),0)
        self.assertEqual(p.ask_depth({**m,"market_type":"other"},"no",18),0)
        self.assertEqual(p.ask_depth({**m,"yes_bid_size_fp":"nan"},"no",18),0)
    def test_explicit_ask_depth_is_preserved(self):
        import paper_engine as p
        self.assertEqual(p.ask_depth({"yes_ask_size_fp":"5.75"},"yes",42),5.75)
        self.assertEqual(p.ask_depth({"no_ask_size_fp":"3.20"},"no",42),3.2)
        self.assertEqual(p.ask_depth({},"no",42),0)
    def test_multi_contract_accounting(self):
        import paper_engine as p
        x=dict(ask_cents=47,quantity=10,estimated_fees_cents=30,side="yes",status="SETTLED",result="yes",forecast_probability=.7,net_pnl_cents=500)
        self.assertEqual(p.settlement_pnl(x,"yes"),500)
        self.assertEqual(p.settlement_pnl(x,"no"),-500)
        self.assertEqual(p.metrics([x])["available_cash_cents"],100500)
        x.update(status="OPEN")
        self.assertEqual(p.metrics([x])["available_cash_cents"],99500)
if __name__=="__main__":unittest.main()
