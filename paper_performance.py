"""Reproducible paper-journal performance report. No exchange trading."""
import csv,datetime,json,pathlib
ROOT=pathlib.Path(__file__).parent
DATA=ROOT/"data";DOCS=ROOT/"docs"
def tier(row):
    source=str(row.get("source","")).upper()
    if source.startswith("VALIDATED"):return "validated"
    if source.startswith("EXPERIMENTAL"):return "experimental"
    return "exploratory_baseline"
def score(rows):
    groups={}
    for name in ("validated","experimental","exploratory_baseline"):
        part=[x for x in rows if tier(x)==name]
        settled=sorted((x for x in part if x.get("status")=="SETTLED"),key=lambda x:(x.get("market_close",""),x.get("entry_utc",""),x.get("ticker","")))
        open_rows=[x for x in part if x.get("status")=="OPEN"]
        pnl=0;peak=0;drawdown=0;wins=0;brier=[]
        for x in settled:
            amount=float(x["net_pnl_cents"])/100
            pnl+=amount;peak=max(peak,pnl);drawdown=max(drawdown,peak-pnl)
            win=x.get("side")==x.get("result")
            wins+=int(win)
            brier.append((float(x["forecast_probability"])-int(win))**2)
        fees=sum(float(x.get("estimated_fees_cents") or 0) for x in part)/100
        groups[name]={"entries":len(part),"open":len(open_rows),"settled":len(settled),
                     "wins":wins,"losses":len(settled)-wins,
                     "estimated_fees_dollars":round(fees,2),"realized_net_pnl_dollars":round(pnl,2),
                     "realized_sequence_max_drawdown_dollars":round(drawdown,2),
                     "settled_brier":round(sum(brier)/len(brier),5) if brier else None}
    return groups
def main():
    path=DATA/"paper_trades.csv"
    with path.open(newline="",encoding="utf-8") as f:rows=list(csv.DictReader(f))
    groups=score(rows)
    report={"generated_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "starting_bankroll_dollars":1000,"ending_realized_bankroll_dollars":round(1000+sum(v["realized_net_pnl_dollars"] for v in groups.values()),2),
            "groups":groups,
            "caveats":["Paper fills are hypothetical, not exchange executions",
                       "Fees are estimates and may differ by market or size",
                       "Drawdown is measured only along settled trades ordered by their recorded close time, not intraday account equity",
                       "Baseline simulations without documented edge are not evidence-backed strategies",
                       "A single settlement cannot validate profitability"]}
    DOCS.mkdir(exist_ok=True)
    (DOCS/"paper_performance.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print("Paper performance:",{k:(v["settled"],v["realized_net_pnl_dollars"]) for k,v in groups.items()})
if __name__=="__main__":main()
