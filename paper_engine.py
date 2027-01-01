"""Evaluate independently entered forecasts, log paper entries, settle via Kalshi public API. Never trade."""
import csv,json,urllib.request,urllib.parse,pathlib,datetime,math,collections,re
from nfl_experimental_forecasts import get_json,build_ticker,SUMMARY as NFL_SUMMARY
from nba_experimental_forecasts import ticker_for,SUMMARY as NBA_SUMMARY
ROOT=pathlib.Path(__file__).parent; DATA=ROOT/"data";DATA.mkdir(exist_ok=True)
NOW=datetime.datetime.now(datetime.timezone.utc)
FIELDS=["ticker","side","forecast_probability","ask_cents","quantity","entry_utc","source","rationale","market_close","status","result","net_pnl_cents","estimated_fees_cents"]
def rows(path):
    with path.open(encoding="utf-8",newline="") as f:return list(csv.DictReader(f))
def write(path,fields,items):
    with path.open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore");w.writeheader();w.writerows(items)
def market(ticker):
    url="https://external-api.kalshi.com/trade-api/v2/markets/"+urllib.parse.quote(ticker,safe="")
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"PaperResearchScanner/1.0"}),timeout=25) as r:return json.load(r)["market"]
def numeric(m,k):
    v=m.get(k+"_dollars")
    if v is not None:return round(float(v)*100,3)
    v=m.get(k)
    return float(v) if v is not None else None
START_CENTS=100000
MAX_POSITION_CENTS=500
MAX_OPEN_CENTS=10000
def cost(x):
    return float(x["ask_cents"])*int(x["quantity"])+float(x["estimated_fees_cents"])
def settlement_pnl(x,result):
    return round((100*int(x["quantity"]) if result==x["side"] else 0)-cost(x),3)
def metrics(journal):
    settled=[x for x in journal if x["status"]=="SETTLED"]
    opened=[x for x in journal if x["status"]=="OPEN"]
    pnl=sum(float(x["net_pnl_cents"]) for x in settled)
    risk=sum(cost(x) for x in opened)
    wins=sum(x["result"]==x["side"] for x in settled)
    return {"paper_trades":len(journal),"settled_trades":len(settled),"wins":wins,"losses":len(settled)-wins,
            "estimated_paper_net_pnl_cents":round(pnl,3),"available_cash_cents":round(START_CENTS+pnl-risk,3),
            "open_risk_cents":round(risk,3),"realized_bankroll_cents":round(START_CENTS+pnl,3),
            "settled_brier":round(sum((float(x["forecast_probability"])-(x["result"]==x["side"]))**2 for x in settled)/len(settled),5) if settled else None}
def quantity_for(price,depth,cash,risk):
    if not all(math.isfinite(x) for x in (price,depth,cash,risk)):return 0
    return max(0,min(math.floor(depth),math.floor(min(MAX_POSITION_CENTS,cash,MAX_OPEN_CENTS-risk)/(price+3))))
def ask_depth(m,side,price):
    """Return displayed ask depth, or matching complementary bid depth if omitted.

    Kalshi binary markets express a NO ask as a YES bid at 100 minus
    the ask price, with identical quantity. Never infer depth if the
    paired price does not match, or override an explicit zero.
    """
    direct=m.get(side+"_ask_size_fp")
    if direct is None:
        if m.get("market_type")!="binary":return 0.0
        other="no" if side=="yes" else "yes"
        bid=numeric(m,other+"_bid")
        if bid is None or not math.isfinite(bid) or not math.isclose(bid+price,100,abs_tol=0.000001):return 0.0
        direct=m.get(other+"_bid_size_fp")
    try:
        depth=float(direct)
    except (TypeError,ValueError,OverflowError):
        return 0.0
    return depth if math.isfinite(depth) and depth>0 else 0.0
def sport_key(ticker):
    """One exposure per outright sports event, including opposite team tickers."""
    if ticker.startswith(("KXNFLGAME-","KXNBAGAME-")):
        return ticker.rsplit("-",1)[0]
    return ticker

def pregame_confirmed(ticker, reason, issued, now, fetch=get_json):
    """Require the live independent schedule, precise ticker and unstarted status.
    Market close can occur days after kickoff. Missing evidence fails closed.
    """
    if not ticker.startswith(("KXNFLGAME-","KXNBAGAME-")):
        return True
    eid=re.search(r"(?:^|;\s*)espn_event_id=(\d+)(?:;|$)",reason)
    stamp=re.search(r"(?:^|;\s*)event_start_utc=([^;]+)(?:;|$)",reason)
    if not eid or not stamp:return False
    try:
        start=datetime.datetime.fromisoformat(stamp.group(1).strip().replace("Z","+00:00"))
        if start.tzinfo is None or not issued<start or not now<start:return False
        nfl=ticker.startswith("KXNFLGAME-")
        summary=fetch((NFL_SUMMARY if nfl else NBA_SUMMARY)+"?event="+eid.group(1))
        header=summary["header"]
        if str(header["id"])!=eid.group(1):return False
        comp=header["competitions"][0]
        if comp["status"]["type"]["name"]!="STATUS_SCHEDULED":return False
        actual=datetime.datetime.fromisoformat(comp["date"].replace("Z","+00:00"))
        if actual!=start or actual<=now:return False
        teams={s["homeAway"]:s["team"]["abbreviation"] for s in comp["competitors"]}
        builder=build_ticker if nfl else ticker_for
        return ticker in {builder(actual,teams["away"],teams["home"],team) for team in teams.values()}
    except (OSError,KeyError,ValueError,TypeError,IndexError,AttributeError,OverflowError):
        return False

def options_for(ticker,p,yes,no,source):
    # Generator probabilities are lower bounds for YES, NOT calibrated point
    # estimates. Their complements are upper bounds on NO; never trade those.
    if ticker.startswith(("KXNFLGAME-","KXNBAGAME-")) and source.startswith("EXPERIMENTAL ESPN"):
        return [("yes",p,yes)]
    return [("yes",p,yes),("no",1-p,no)]

def archive_sports_observations():
    """Preserve first contemporaneous mapped observation per ticker for later scoring.
    Rejections are observations, not orders or forecasts admitted to the engine."""
    dest=DATA/"sports_forecast_observations.csv"
    fields=["ticker","observed_utc","event_start_utc","espn_game_id","espn_probability","book_probability","book_provider","yes_ask_cents","ask_depth","decision"]
    history={r["ticker"]:r for r in (rows(dest) if dest.exists() else [])}
    counts={}
    for league in ("nfl","nba"):
        path=ROOT/"docs"/(league+"_experimental_forecasts.json")
        if not path.exists():continue
        report=json.loads(path.read_text(encoding="utf-8"))
        counts[league]=len(report.get("audited",[]))
        for a in report.get("audited",[]):
            ticker=a.get("ticker")
            if not ticker or ticker in history or not a.get("espn_game_id") or not a.get("event_start_utc"):continue
            try:
                observed=datetime.datetime.fromisoformat(report["generated_utc"].replace("Z","+00:00"))
                start=datetime.datetime.fromisoformat(a["event_start_utc"].replace("Z","+00:00"))
                if not observed<start:continue
            except (ValueError,TypeError,KeyError):continue
            history[ticker]={"ticker":ticker,"observed_utc":report["generated_utc"],
                "event_start_utc":a["event_start_utc"],"espn_game_id":a["espn_game_id"],
                "espn_probability":a["ESPN_FPI"],"book_probability":a["bookmaker_no_vig"],
                "book_provider":a["bookmaker_provider"],
                "yes_ask_cents":a.get("kalshi_yes_ask_cents",a.get("yes_ask_cents")),
                "ask_depth":a.get("top_ask_depth",a.get("observed_ask_size")),"decision":a["decision"]}
    write(dest,fields,sorted(history.values(),key=lambda x:(x["observed_utc"],x["ticker"])))
    return counts,len(history)

def run():
    fpath=DATA/"forecasts.csv"; jpath=DATA/"paper_trades.csv"
    manual_forecasts=rows(fpath) if fpath.exists() else []
    experimental_path=DATA/"nfl_experimental_forecasts.csv"
    experimental_forecasts=rows(experimental_path) if experimental_path.exists() else []
    nba_path=DATA/"nba_experimental_forecasts.csv"
    nba_forecasts=rows(nba_path) if nba_path.exists() else []
    forecasts=manual_forecasts+experimental_forecasts+nba_forecasts
    journal=rows(jpath) if jpath.exists() else []
    existing={x["ticker"]+"|"+x["side"]+"|"+x["forecast_utc"] if "forecast_utc" in x else x["ticker"]+"|"+x["side"]+"|"+x["entry_utc"] for x in journal}
    # No fabricated probabilities: only independently authored, timestamped forecasts.
    for f in forecasts:
        ticker=f.get("ticker","").strip();source=f.get("forecast_source","").strip();reason=f.get("reason","").strip()
        issued=f.get("forecast_utc","").strip()
        if not ticker or not source or not reason or not issued:continue
        try:
            t=datetime.datetime.fromisoformat(issued.replace("Z","+00:00"))
            p=float(f.get("yes_probability",""))
            if t.tzinfo is None or t>NOW or (NOW-t).total_seconds()>7200 or not .01<=p<=.99:continue
        except (ValueError,TypeError):continue
        # Conservative policy: no duplicate positions per ticker, no retrospective signals.
        if any(sport_key(x["ticker"])==sport_key(ticker) for x in journal):continue
        try:
            m=market(ticker)
            if m.get("ticker")!=ticker or m.get("status") not in ("active","open"):continue
            now=datetime.datetime.now(datetime.timezone.utc)
            if not pregame_confirmed(ticker,reason,t,now):
                print("Skipped forecast",ticker,"unverified or started sports event")
                continue
            close=datetime.datetime.fromisoformat(m["close_time"].replace("Z","+00:00"))
            if close<=NOW+datetime.timedelta(hours=1):continue
            occurrence=m.get("occurrence_datetime")
            if occurrence and datetime.datetime.fromisoformat(occurrence.replace("Z","+00:00"))<=NOW:continue
            yes=numeric(m,"yes_ask");no=numeric(m,"no_ask")
            options=options_for(ticker,p,yes,no,source)
            # Simple conservative fees estimate (not an exact Kalshi fee quote): 3 cents / contract round trip.
            eligible=[(s,prob,price,prob*100-price-3) for s,prob,price in options if price is not None and 1<=price<=99]
            if not eligible:continue
            side,prob,price,ev=max(eligible,key=lambda x:x[3])
            if ev<8:continue
            depth=ask_depth(m,side,price)
            state=metrics(journal)
            qty=quantity_for(price,depth,state["available_cash_cents"],state["open_risk_cents"])
            if qty<1:continue
            journal.append({"ticker":ticker,"side":side,"forecast_probability":round(prob,4),"ask_cents":price,"quantity":qty,"entry_utc":now.isoformat(),"source":source,"rationale":reason,"market_close":m["close_time"],"status":"OPEN","result":"","net_pnl_cents":"","estimated_fees_cents":3*qty})
        except (OSError,KeyError,ValueError,TimeoutError) as e:
            print("Skipped forecast",ticker,type(e).__name__)
    for x in journal:
        if x["status"]!="OPEN":continue
        try:
            m=market(x["ticker"])
            # Only settle confirmed terminal market outcomes.
            if m.get("status") not in ("finalized",):continue
            result=str(m.get("result","")).lower()
            if result not in ("yes","no"):continue
            win=result==x["side"]
            entry=float(x["ask_cents"]);fees=float(x["estimated_fees_cents"])
            x.update(status="SETTLED",result=result,net_pnl_cents=settlement_pnl(x,result))
        except (OSError,KeyError,ValueError,TimeoutError) as e:
            print("Settlement deferred",x["ticker"],type(e).__name__)
    write(jpath,FIELDS,journal)
    settled=[x for x in journal if x["status"]=="SETTLED"]
    statuspath=DATA/"status.json"
    state=json.loads(statuspath.read_text()) if statuspath.exists() else {}
    sports_counts,sports_history=archive_sports_observations()
    state.update(metrics(journal),forecast_inputs=len(forecasts),
                 sports_contracts_audited=sports_counts,sports_forward_observations=sports_history,
                 manual_forecast_inputs=len(manual_forecasts),
                 experimental_forecast_inputs=len(experimental_forecasts)+len(nba_forecasts),
                 nba_experimental_forecast_inputs=len(nba_forecasts),
                 experimental_paper_trades=sum(str(z.get("source","")).startswith("EXPERIMENTAL") for z in journal),
                 validated_paper_trades=0,
                 note="EXPERIMENTAL hypothesis-led paper simulations only; NO calibrated or validated edge. Assumed 3c per contract; displayed depth is not a guaranteed fill; series fee exceptions unverified. No exchange orders.")
    statuspath.write_text(json.dumps(state,indent=2),encoding="utf-8")
    # The mobile dashboard must reflect the actual paper journal, not a static zero.
    dashboard=ROOT/"docs"/"index.html"
    if dashboard.exists():
        page=dashboard.read_text(encoding="utf-8")
        page=page.replace("No eligible paper trade forecasts have been entered yet.",
                          "Only independently sourced and gated hypothetical tickets appear in the GitHub paper journal.")
        page=page.replace("Research-only weather ensemble model active; no validated trade signals or paper fills.",
                          "Unvalidated experimental paper simulations only; no demonstrated trading edge or real fills.")
        section=("<section id='paper-journal-status' style='background:#1c2c42;border-radius:14px;"
                 "padding:18px;margin:18px 0'><h2>Paper journal (hypothetical only)</h2><p>"
                 "<strong>"+str(len(journal))+"</strong> simulated entries · "
                 "<strong>"+str(sum(z.get('status')=='OPEN' for z in journal))+"</strong> open · "
                 "<strong>"+str(len(settled))+"</strong> settled</p><p>"
                 "Experimental positions are not validated trades or guaranteed fills. "
                 "No real orders are transmitted.</p><p>"
                 "<a href='https://github.com/hpsyntheticoilsusa-gif/kalshi-ai-paper-trader/blob/main/data/paper_trades.csv'>"
                 "View timestamped GitHub paper journal</a> · "
                 "<a href='./nfl_experimental_forecasts.json'>View NFL forecast decisions and rejects</a>"
                 "</p></section>")
        page=page.replace("</body></html>",section+"</body></html>")
        dashboard.write_text(page,encoding="utf-8")
    print("Paper journal:",len(journal),"entries,",len(settled),"settled")
if __name__=="__main__":run()