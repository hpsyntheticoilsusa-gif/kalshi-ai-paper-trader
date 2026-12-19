"""Independent NBA moneyline research -> existing experimental forecast ledger.
Strict exact ESPN-to-Kalshi mapping, event/time and quote checks. No exchange orders.
"""
import csv,datetime as dt,json,math,pathlib,urllib.parse
from collections import Counter
from zoneinfo import ZoneInfo
from nfl_experimental_forecasts import get_json,odds_pair,projected,one_side_projection,safe_price
ROOT=pathlib.Path(__file__).parent; DATA=ROOT/"data"; DOCS=ROOT/"docs"
API="https://external-api.kalshi.com/trade-api/v2"
SCORE="https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
SUMMARY="https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary"
OUT=DATA/"nba_experimental_forecasts.csv"
COLS=["ticker","yes_probability","forecast_utc","forecast_source","reason"]
# Explicit ESPN abbreviations where needed; never fuzzy-match a Kalshi contract.
CODES={"WSH":"WAS","GS":"GSW","NY":"NYK","SA":"SAS","NO":"NOP","PHO":"PHX"}
def code(v):return CODES.get(str(v).upper(),str(v).upper())
def ticker_for(kickoff,away,home,selected):
    stamp=kickoff.astimezone(ZoneInfo("America/New_York")).strftime("%y%b%d").upper()
    return "KXNBAGAME-"+stamp+code(away)+code(home)+"-"+code(selected)
def exact_winner(m,ticker,team):
    title=str(m.get("title") or "").strip().lower()
    name=str(team.get("displayName") or "").lower()
    location=str(team.get("location") or "").lower()
    return (m.get("ticker")==ticker and m.get("status") in ("active","open")
            and "wins" in title and bool(location)
            and (title.startswith(location) or (name and title.startswith(name))))
def main():
    now=dt.datetime.now(dt.timezone.utc); DATA.mkdir(exist_ok=True);DOCS.mkdir(exist_ok=True)
    reject=Counter(); audited=[];chosen=[];events={};days=0
    # Fetch next three basketball calendar dates; retain only verified future tipoffs.
    start=now.astimezone(ZoneInfo("America/New_York")).date()
    for offset in range(4):
        date=start+dt.timedelta(days=offset)
        try:
            data=get_json(SCORE+"?dates="+date.strftime("%Y%m%d")+"&limit=100")
            days+=1
            for game in data.get("events") or []:
                if game.get("id"):events[str(game["id"])]=game
        except (OSError,ValueError,KeyError) as e:
            reject["scoreboard_unavailable"]+=1
    for game in events.values():
        try:
            if ((game.get("status") or {}).get("type") or {}).get("name")!="STATUS_SCHEDULED":
                reject["not_scheduled"]+=1;continue
            tip=dt.datetime.fromisoformat(game["date"].replace("Z","+00:00"))
            if not now+dt.timedelta(hours=1)<tip<=now+dt.timedelta(days=3):
                reject["outside_pregame_window"]+=1;continue
            comp=(game.get("competitions") or [])[0]
            teams={s.get("homeAway"):s.get("team") for s in comp.get("competitors") or []}
            if not teams.get("home") or not teams.get("away"):
                reject["missing_teams"]+=1;continue
            eid=str(game["id"])
            try: summary=get_json(SUMMARY+"?event="+urllib.parse.quote(eid))
            except (OSError,ValueError,KeyError):
                reject["missing_summary"]+=1;continue
            # Independent projection and independent sportsbook price must both exist.
            fpi=projected(summary)
            book=(odds_pair(comp) or odds_pair({"odds":summary.get("pickcenter") or []})
                  or odds_pair({"odds":(summary.get("header") or {}).get("odds") or []}))
            if not fpi or not book:
                reject["missing_independent_projection_or_book"]+=1;continue
            choices=[]
            for side in ("home","away"):
                team=teams[side]
                ticker=ticker_for(tip,teams["away"]["abbreviation"],teams["home"]["abbreviation"],team["abbreviation"])
                try: market=get_json(API+"/markets/"+urllib.parse.quote(ticker))["market"]
                except (OSError,ValueError,KeyError):
                    reject["missing_exact_contract"]+=1;continue
                if not exact_winner(market,ticker,team):
                    reject["contract_title_or_status_mismatch"]+=1;continue
                # Event start is authoritative for pregame exclusion; close is not tipoff.
                if market.get("occurrence_datetime"):
                    occurrence=dt.datetime.fromisoformat(market["occurrence_datetime"].replace("Z","+00:00"))
                    if abs((occurrence-tip).total_seconds())>24*3600:
                        reject["event_time_mismatch"]+=1;continue
                ask=safe_price(market,"yes_ask")
                try:depth=float(market.get("yes_ask_size_fp") or 0)
                except (ValueError,TypeError):depth=0
                result,why=one_side_projection(fpi[side],book[side],ask,depth)
                audit={"ticker":ticker,"espn_game_id":eid,"game":game.get("name"),"side":side,
                       "event_start_utc":tip.isoformat(),"ESPN_FPI":round(fpi[side],4),"bookmaker_no_vig":round(book[side],4),
                       "bookmaker_provider":book["provider"],
                       "yes_ask_cents":round(ask,3) if math.isfinite(ask) else None,
                       "observed_ask_size":depth,"decision":why or "EXPERIMENTAL_FORECAST"}
                audited.append(audit)
                if why: reject[why]+=1
                else:
                    audit.update(result)
                    choices.append(audit)
            if choices:chosen.append(max(choices,key=lambda v:v["estimated_net_edge_cents"]))
        except (KeyError,TypeError,ValueError,IndexError,OverflowError):
            reject["malformed_game_or_time"]+=1
    chosen.sort(key=lambda c:(-c["estimated_net_edge_cents"],c["ticker"]))
    records=[]
    for c in chosen:
        reason=("EXPERIMENTAL ONLY; espn_event_id="+c["espn_game_id"]+"; event_start_utc="+c["event_start_utc"]+
                "; ESPN FPI "+str(c["ESPN_FPI"])+"; "+c["bookmaker_provider"]+
                " no-vig "+str(c["bookmaker_no_vig"])+
                "; conservative probability "+str(round(c["probability"],4))+
                "; current Kalshi YES ask "+str(c["yes_ask_cents"])+
                "c; illustrative net edge "+str(c["estimated_net_edge_cents"])+
                "c after estimated 3c fee; settlement and actual fills unverified")
        records.append({"ticker":c["ticker"],"yes_probability":format(c["probability"],".4f"),
                        "forecast_utc":now.isoformat(),"forecast_source":"EXPERIMENTAL ESPN NBA matchup predictor and ESPN-listed sportsbook",
                        "reason":reason})
    with OUT.open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=COLS);writer.writeheader();writer.writerows(records)
    report={"generated_utc":now.isoformat(),"scope":"NBA outright game-winner only; no spread, total or prop predictions",
            "scoreboard_days_succeeded":days,"scheduled_games_seen":len(events),
            "qualifying_forecasts":len(records),"confirmed_journal_entries":0,
            "status":"EXPERIMENTAL_RESEARCH_NOT_VALIDATED","rejected_reasons":dict(reject),
            "signals":chosen,"audited":audited,
            "warning":"Only accepted forecasts go to paper engine. No exchange orders, exact series fees or executable fills verified."}
    (DOCS/"nba_experimental_forecasts.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print("NBA independent forecast gate:",len(records),"qualifying;",dict(reject))
if __name__=="__main__":main()
