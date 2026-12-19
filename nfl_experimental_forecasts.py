"""Conservative NFL experimental forecast discovery, using public data only.

Creates timestamped research forecasts for the existing paper engine. It does
NOT submit exchange orders. It requires a matching game, an ESPN projection,
a separately priced bookmaker moneyline and a fresh Kalshi ask with depth.
Uncalibrated research; not validated trading signals or guaranteed fills.
"""
import csv
import datetime as dt
import json
import math
import pathlib
import urllib.parse
import urllib.request
from collections import Counter
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).parent
DATA = ROOT / "data"
DOCS = ROOT / "docs"
BASE = "https://external-api.kalshi.com/trade-api/v2"
SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"
SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary"
HEADERS = {"User-Agent": "KalshiPaperResearch/1.0", "Accept": "application/json"}
COLUMNS = ["ticker", "yes_probability", "forecast_utc", "forecast_source", "reason"]
OUT = DATA / "nfl_experimental_forecasts.csv"
MAX_FPI_BOOK_DISAGREEMENT = 0.075
MIN_NET_EDGE_CENTS = 8.0
FEE_ASSUMPTION_CENTS = 3.0

def get_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=22) as response:
        return json.load(response)

def american_probability(value):
    """Fractional implied probability, before vig removal."""
    v = float(value)
    if not math.isfinite(v) or abs(v) < 100:
        raise ValueError("Invalid American odds")
    return abs(v) / (abs(v) + 100) if v < 0 else 100 / (v + 100)

def odds_pair(comp):
    """Get one contemporaneously retrieved two-sided sportsbook line."""
    for item in comp.get("odds") or []:
        home = (item.get("homeTeamOdds") or {}).get("moneyLine")
        away = (item.get("awayTeamOdds") or {}).get("moneyLine")
        try:
            h = american_probability(home)
            a = american_probability(away)
            if 0.9 <= h + a <= 1.2:
                return {"home": h / (h + a), "away": a / (h + a),
                        "provider": (item.get("provider") or {}).get("name", "ESPN-listed sportsbook")}
        except (ValueError, TypeError, ZeroDivisionError):
            continue
    return None

def projected(summary):
    """ESPN matchup predictor probabilities (not derived from Kalshi prices)."""
    block = summary.get("predictor") or summary.get("matchupPredictor") or {}
    if not isinstance(block, dict):
        return None
    try:
        h = float((block.get("homeTeam") or {}).get("gameProjection"))
        a = float((block.get("awayTeam") or {}).get("gameProjection"))
    except (TypeError, ValueError):
        return None
    if h > 1 and a > 1:
        h /= 100
        a /= 100
    if not (0.01 < h < 0.99 and 0.01 < a < 0.99 and abs((h + a) - 1) < 0.02):
        return None
    return {"home": h, "away": a}

def code(abbreviation):
    return {"WSH": "WAS", "JAX": "JAC", "LA": "LAR"}.get(str(abbreviation).upper(),
                                                            str(abbreviation).upper())

def build_ticker(kickoff, away, home, selection):
    local = kickoff.astimezone(ZoneInfo("America/New_York"))
    stamp = local.strftime("%y%b%d").upper()
    return f"KXNFLGAME-{stamp}{code(away)}{code(home)}-{code(selection)}"

def one_side_projection(model_probability, book_probability, ask_cents, available_depth):
    """Conservative experimental gate: prefer smaller of two independent estimates."""
    vals = [model_probability, book_probability, ask_cents, available_depth]
    if not all(math.isfinite(x) for x in vals):
        return None, "nonfinite_input"
    if not (0.01 < model_probability < 0.99 and 0.01 < book_probability < 0.99):
        return None, "invalid_probability"
    if abs(model_probability - book_probability) > MAX_FPI_BOOK_DISAGREEMENT:
        return None, "model_book_disagree"
    if not (1 <= ask_cents <= 99 and available_depth >= 1):
        return None, "no_price_or_depth"
    p = min(model_probability, book_probability)
    net_edge = p * 100 - ask_cents - FEE_ASSUMPTION_CENTS
    if net_edge < MIN_NET_EDGE_CENTS:
        return None, "insufficient_edge"
    return {"probability": p, "estimated_net_edge_cents": round(net_edge, 2)}, None

def safe_price(market, name):
    try:
        v = market.get(name + "_dollars")
        if v is not None:
            return float(v) * 100
        v = market.get(name)
        return float(v) if v is not None else math.nan
    except (TypeError, ValueError):
        return math.nan

def main():
    now = dt.datetime.now(dt.timezone.utc)
    DATA.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    rejection = Counter()
    audited = []
    selected = []
    starts = now.astimezone(ZoneInfo("America/New_York")).date()
    # ESPN NFL Site v2 returns HTTP 400 for date ranges; fetch single days
    # individually and de-duplicate by stable ESPN event ID.
    by_id = {}
    successful_days = 0
    for day_offset in range(4):
        date = starts + dt.timedelta(days=day_offset)
        url = SCOREBOARD + "?dates=" + date.strftime("%Y%m%d") + "&limit=100"
        try:
            daily = get_json(url).get("events", [])
            successful_days += 1
            for event in daily:
                event_id = str(event.get("id") or "")
                if event_id:
                    by_id[event_id] = event
        except (OSError, ValueError, KeyError) as exc:
            print("ESPN single-day scoreboard unavailable:", date.isoformat(), type(exc).__name__)
            rejection["scoreboard_day_unavailable"] += 1
    events = list(by_id.values())
    source_available = successful_days > 0
    if not source_available:
        rejection["scoreboard_unavailable"] += 1

    for event in events:
        try:
            comp = (event.get("competitions") or [])[0]
            if ((event.get("status") or {}).get("type") or {}).get("name") != "STATUS_SCHEDULED":
                rejection["not_scheduled"] += 1
                continue
            kickoff = dt.datetime.fromisoformat(event["date"].replace("Z", "+00:00"))
            if kickoff <= now + dt.timedelta(hours=1) or kickoff > now + dt.timedelta(days=3):
                rejection["outside_pregame_window"] += 1
                continue
            sides = {s.get("homeAway"): s for s in comp.get("competitors", [])}
            if set(sides) != {"home", "away"}:
                rejection["unmatched_teams"] += 1
                continue
            ht = sides["home"]["team"]
            at = sides["away"]["team"]
            home = code(ht["abbreviation"])
            away = code(at["abbreviation"])
            game_id = str(event["id"])
            # ESPN scoreboard may omit odds; summary usually exposes pickcenter.
            try:
                summary = get_json(SUMMARY + "?event=" + urllib.parse.quote(game_id))
            except (OSError, ValueError, KeyError):
                rejection["missing_espn_summary"] += 1
                continue
            bookmaker = (odds_pair(comp) or
                         odds_pair({"odds": summary.get("pickcenter") or []}) or
                         odds_pair({"odds": (summary.get("header") or {}).get("odds") or []}))
            if bookmaker is None:
                rejection["missing_bookmaker_moneylines"] += 1
                continue
            fpi = projected(summary)
            if fpi is None:
                rejection["missing_espn_projection"] += 1
                continue
            event_picks = []
            for side in ("home", "away"):
                team = ht if side == "home" else at
                selection = home if side == "home" else away
                ticker = build_ticker(kickoff, away, home, selection)
                try:
                    m = get_json(BASE + "/markets/" + urllib.parse.quote(ticker))["market"]
                except (OSError, ValueError, KeyError):
                    rejection["missing_kalshi_contract"] += 1
                    continue
                if m.get("ticker") != ticker or m.get("status") not in ("active", "open"):
                    rejection["inactive_or_mismatched_contract"] += 1
                    continue
                # Strict winner title/city match; no spreads or props.
                location = str(team.get("location") or "").strip().lower()
                title = str(m.get("title") or "").strip().lower()
                if not location or not title.startswith(location) or "wins" not in title:
                    rejection["winner_rule_unverified"] += 1
                    continue
                ask = safe_price(m, "yes_ask")
                try:
                    depth = float(m.get("yes_ask_size_fp") or 0)
                except (ValueError, TypeError):
                    depth = 0
                choice, why = one_side_projection(fpi[side], bookmaker[side], ask, depth)
                item = {"ticker": ticker, "game": event.get("name"), "side": side,
                        "espn_game_id": game_id, "event_start_utc": kickoff.isoformat(),
                        "ESPN_FPI": round(fpi[side], 4), "bookmaker_no_vig": round(bookmaker[side], 4),
                        "bookmaker_provider": bookmaker["provider"],
                        "kalshi_yes_ask_cents": round(ask, 3) if math.isfinite(ask) else None,
                        "top_ask_depth": depth, "classification": "EXPERIMENTAL_RESEARCH_ONLY"}
                if why:
                    rejection[why] += 1
                    item["decision"] = why
                else:
                    item.update(choice, decision="EXPERIMENTAL_FORECAST", source_event_id=game_id)
                    event_picks.append(item)
                audited.append(item)
            if event_picks:
                selected.append(max(event_picks, key=lambda p: p["estimated_net_edge_cents"]))
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            rejection["malformed_event"] += 1
            print("Skipped malformed ESPN NFL event:", type(exc).__name__)

    # Never generate two opposing game-winner signals for the same game.
    selected.sort(key=lambda x: (-x["estimated_net_edge_cents"], x["ticker"]))
    rows = []
    for signal in selected:
        rationale = (
            f"EXPERIMENTAL ONLY; espn_event_id={signal['source_event_id']}; event_start_utc={signal['event_start_utc']}; "
            f"ESPN FPI {signal['ESPN_FPI']:.4f}; {signal['bookmaker_provider']} no-vig "
            f"{signal['bookmaker_no_vig']:.4f}; conservative minimum "
            f"{signal['probability']:.4f}; observed Kalshi YES ask "
            f"{signal['kalshi_yes_ask_cents']:.3f}c; "
            f"illustrative after-3c edge {signal['estimated_net_edge_cents']:.2f}c; "
            "not calibrated or guaranteed executable; check injury changes and settlement"
        )
        rows.append({"ticker": signal["ticker"], "yes_probability": f"{signal['probability']:.4f}",
                     "forecast_utc": now.isoformat(), "forecast_source":
                         "EXPERIMENTAL ESPN FPI and ESPN-listed sportsbook",
                     "reason": rationale})
    with OUT.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    report = {"generated_utc": now.isoformat(), "source_available": source_available,
              "source": "ESPN public NFL scoreboard and game summary; Kalshi public market API",
              "scoreboard_days_succeeded": successful_days,
              "status": "EXPERIMENTAL_NOT_CALIBRATED",
              "confirmed_paper_entries": 0,
              "qualifying_forecasts": len(rows),
              "safety": "Not validated profitable edges or executable fills. All positions hypothetical. No actual orders.",
              "model_book_disagreement_cap": MAX_FPI_BOOK_DISAGREEMENT,
              "minimum_illustrative_edge_cents": MIN_NET_EDGE_CENTS,
              "fee_assumption_cents": FEE_ASSUMPTION_CENTS,
              "rejected_reasons": dict(rejection), "signals": selected, "audited": audited}
    (DOCS / "nfl_experimental_forecasts.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Experimental NFL discovery:", len(events), "games,", len(rows), "conditional forecasts;", dict(rejection))

if __name__ == "__main__":
    main()
