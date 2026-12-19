"""Forward NFL/NBA forecast scoring, observation only; never places paper or exchange orders."""
import csv,datetime as dt,json,math,pathlib
from collections import Counter
from paper_engine import market
ROOT=pathlib.Path(__file__).parent
DATA=ROOT/"data";DOCS=ROOT/"docs"
SOURCE=DATA/"sports_forecast_observations.csv"
DEST=DATA/"sports_forward_outcomes.csv"
FIELDS=["ticker","event_key","checked_utc","market_status","result"]
def read(path):
    if not path.exists():return []
    with path.open(encoding="utf-8",newline="") as f:return list(csv.DictReader(f))
def write(path,fields,records):
    with path.open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(records)
def parse_time(value):
    value=dt.datetime.fromisoformat(value.replace("Z","+00:00"))
    if value.tzinfo is None:raise ValueError("timezone required")
    return value
def representative(observations):
    """One earliest valid pregame observation per ESPN game; no outcome-based selection."""
    chosen={}
    for r in observations:
        try:
            ticker=r["ticker"]
            league=ticker.split("-",1)[0]
            if league not in ("KXNFLGAME","KXNBAGAME") or not str(r["espn_game_id"]).isdigit():continue
            observed=parse_time(r["observed_utc"]);start=parse_time(r["event_start_utc"])
            p=float(r["espn_probability"]);b=float(r["book_probability"])
            if not observed<start or not all(math.isfinite(x) and 0<x<1 for x in (p,b)):continue
            key=league+"|"+str(r["espn_game_id"])
            row={**r,"event_key":key,"observed":observed,"start":start,"p":p,"b":b}
            if key not in chosen or (observed,ticker)<(chosen[key]["observed"],chosen[key]["ticker"]):
                chosen[key]=row
        except (KeyError,ValueError,TypeError,AttributeError):continue
    return sorted(chosen.values(),key=lambda r:(r["start"],r["ticker"]))
def resolve(observations,previous,now,fetch=market,limit=75):
    """Only query events past their scheduled start + 3h; record final exchange outcome once.
    This is not independent verification of Kalshi's official settlement source."""
    old={r["ticker"]:r for r in previous}
    pending=[r for r in observations if r["start"]+dt.timedelta(hours=3)<=now and
             not (old.get(r["ticker"],{}).get("market_status")=="finalized" and
                  old.get(r["ticker"],{}).get("result") in ("yes","no"))]
    pending.sort(key=lambda r:(old.get(r["ticker"],{}).get("checked_utc",""),r["start"],r["ticker"]))
    for r in pending[:limit]:
        ticker=r["ticker"]
        out={"ticker":ticker,"event_key":r["event_key"],"checked_utc":now.isoformat(),"market_status":"fetch_error","result":""}
        try:
            m=fetch(ticker)
            if m.get("ticker")!=ticker:raise ValueError("ticker mismatch")
            out["market_status"]=str(m.get("status") or "unknown")
            result=str(m.get("result") or "").lower()
            if out["market_status"]=="finalized" and result in ("yes","no"):
                out["result"]=result
        except (OSError,ValueError,KeyError,TypeError,AttributeError):pass
        old[ticker]=out
    return sorted(old.values(),key=lambda r:r["ticker"])
def calculate(reps,outcomes):
    confirmed={r["ticker"]:r["result"] for r in outcomes if r.get("market_status")=="finalized" and r.get("result") in ("yes","no")}
    def summarize(group):
        pairs=[(r["p"],r["b"],int(confirmed[r["ticker"]]=="yes")) for r in group if r["ticker"] in confirmed]
        def avg(values):return round(sum(values)/len(values),5) if values else None
        def loss(p,y):return -(y*math.log(p)+(1-y)*math.log1p(-p))
        bins=[]
        for low,high in ((0,.2),(.2,.4),(.4,.6),(.6,.8),(.8,1)):
            vals=[(p,y) for p,b,y in pairs if low<=p<high]
            bins.append({"range":f"{low:.0%}–{high:.0%}","count":len(vals),"mean_model":avg([p for p,y in vals]),"observed_yes_rate":avg([y for p,y in vals])})
        return {"unique_games":len(group),"finalized_games":len(pairs),"pending_games":len(group)-len(pairs),
                "espn_brier":avg([(p-y)**2 for p,b,y in pairs]),"book_brier":avg([(b-y)**2 for p,b,y in pairs]),
                "espn_log_loss":avg([loss(p,y) for p,b,y in pairs]),"book_log_loss":avg([loss(b,y) for p,b,y in pairs]),
                "minimum_30_game_preliminary_sample":len(pairs)>=30,"reliability_bins":bins}
    return {name:summarize([r for r in reps if r["ticker"].startswith(prefix)]) for name,prefix in (("NFL","KXNFLGAME-"),("NBA","KXNBAGAME-"))}
def main():
    now=dt.datetime.now(dt.timezone.utc)
    observations=read(SOURCE)
    reps=representative(observations)
    outcomes=resolve(reps,read(DEST),now)
    write(DEST,FIELDS,outcomes)
    groups=calculate(reps,outcomes)
    report={"generated_utc":now.isoformat(),"observations":len(observations),"leagues":groups,
            "classification":"FORWARD_OBSERVATION_ONLY","calibration_validated":False,"official_settlement_source_verified":False,
            "warnings":["One deterministic earliest pregame contract per ESPN game; opposite teams are not independent samples.",
                        "Only final exact ticker YES/NO results are scored; source alignment remains unverified.",
                        "No benchmark execution, calibrated trading edge, or profitable strategy is established."]}
    (DOCS/"sports_forward_accuracy.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    status=DATA/"status.json"
    if status.exists():
        state=json.loads(status.read_text(encoding="utf-8"))
        state["sports_forward_scoring"]={k:{a:v[a] for a in ("unique_games","finalized_games","espn_brier","book_brier")} for k,v in groups.items()}
        status.write_text(json.dumps(state,indent=2),encoding="utf-8")
    dash=DOCS/"index.html"
    if dash.exists():
        html="<section style='padding:16px;border-radius:12px;background:#21354b;margin:20px 0'><h2>Independent sports forecast scoring</h2>"
        for k,v in groups.items():
            html+=f"<p>{k}: {v['finalized_games']} finalized / {v['unique_games']} representative games; model Brier {v['espn_brier'] if v['espn_brier'] is not None else 'pending'}; book Brier {v['book_brier'] if v['book_brier'] is not None else 'pending'}.</p>"
        html+="<p>Observation only. Not validated or tradable. <a href='./sports_forward_accuracy.json'>View score report</a>.</p></section>"
        dash.write_text(dash.read_text(encoding="utf-8").replace("</body></html>",html+"</body></html>"),encoding="utf-8")
    print("Sports forward scoring:",{k:(v["finalized_games"],v["unique_games"]) for k,v in groups.items()})
if __name__=="__main__":main()
