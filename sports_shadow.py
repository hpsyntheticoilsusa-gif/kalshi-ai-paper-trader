"""Prospective one-contract research simulations, isolated from the primary ledger.

Only fresh, exactly mapped pregame sports audit reports are used. This is a
policy comparison, not a recommendation, execution record or proven edge.
All quotes, fees, and fills are hypothetical. No write to paper_trades.csv.
"""
import csv
import datetime as dt
import json
import math
import pathlib
from collections import defaultdict

ROOT = pathlib.Path(__file__).parent
DATA, DOCS = ROOT / "data", ROOT / "docs"
FILE = DATA / "sports_shadow_tickets.csv"
FEE = 3.0
ARMS = ("BOOK_FAVORITE_CONTROL", "MODEL_NET_0", "MODEL_NET_2", "STRICT_NET_8")
ALLOWED = {"insufficient_edge", "model_book_disagree", "EXPERIMENTAL_FORECAST"}
FIELDS = ["event_key", "strategy", "ticker", "snapshot_utc", "recorded_utc",
          "event_start_utc", "model_probability", "book_probability", "book_provider",
          "ask_cents", "assumed_fee_cents", "estimated_model_net_cents",
          "estimated_book_net_cents", "original_decision", "status", "result",
          "settlement_checked_utc", "net_pnl_cents"]

def time(value):
    t = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("timezone required")
    return t

def load_rows(path):
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

def write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)

def eligible(report, prefix, now):
    """Require both opposing exact mapped contract observations for a game."""
    try:
        stamp = time(report["generated_utc"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return {}
    if not dt.timedelta(0) <= now - stamp <= dt.timedelta(minutes=15):
        return {}
    grouped = defaultdict(dict)
    for a in report.get("audited", []):
        try:
            ticker, eid, side = a["ticker"], str(a["espn_game_id"]), a["side"]
            start = time(a["event_start_utc"])
            p, b = float(a["ESPN_FPI"]), float(a["bookmaker_no_vig"])
            ask = float(a.get("yes_ask_cents", a.get("kalshi_yes_ask_cents")))
            depth = float(a.get("observed_ask_size", a.get("top_ask_depth")))
            if (not ticker.startswith(prefix + "-") or not eid.isdigit()
                or side not in ("home", "away") or a["decision"] not in ALLOWED
                or not now < start <= now + dt.timedelta(days=3)
                or not all(math.isfinite(x) for x in (p, b, ask, depth))
                or not (0 < p < 1 and 0 < b < 1 and 0 < ask <= 100 and depth >= 1)
                or not a.get("bookmaker_provider")):
                continue
            key = prefix + "|" + eid
            grouped[key][side] = {"ticker": ticker, "start": start, "p": p, "b": b,
                "ask": ask, "snapshot": stamp, "provider": a["bookmaker_provider"],
                "decision": a["decision"], "model_net": round(100*p-ask-FEE, 4),
                "book_net": round(100*b-ask-FEE, 4)}
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
    result = {}
    for key, sides in grouped.items():
        if set(sides) != {"home", "away"}:
            continue
        h, a = sides["home"], sides["away"]
        if (h["ticker"] == a["ticker"] or h["ticker"].rsplit("-",1)[0] != a["ticker"].rsplit("-",1)[0]
            or h["start"] != a["start"] or h["provider"] != a["provider"]
            or abs(h["p"]+a["p"]-1) > .02 or abs(h["b"]+a["b"]-1) > .02):
            continue
        result[key] = [h, a]
    return result

def choose(candidates, strategy):
    if strategy == "BOOK_FAVORITE_CONTROL":
        return max(candidates, key=lambda x:(x["b"], x["ticker"]))
    if strategy == "STRICT_NET_8":
        # Use upstream's exact agreement and minimum-edge test; no relaxations.
        allowed = [x for x in candidates if x["decision"] == "EXPERIMENTAL_FORECAST"]
        score = lambda x: min(x["model_net"], x["book_net"])
    else:
        threshold = 2 if strategy == "MODEL_NET_2" else 0
        allowed = [x for x in candidates if x["model_net"] >= threshold]
        score = lambda x: x["model_net"]
    return max(allowed, key=lambda x:(score(x), x["ticker"])) if allowed else None

def record(reports, previous, now):
    """Freeze one first observed eligible snapshot, including PASS, per game/arm."""
    rows = [dict(x) for x in previous]
    seen = {(x["event_key"], x["strategy"]) for x in rows}
    for prefix, report in reports.items():
        for key, candidates in sorted(eligible(report, prefix, now).items()):
            for arm in ARMS:
                if (key, arm) in seen:
                    continue
                x = choose(candidates, arm)
                base = {k: "" for k in FIELDS}
                base.update(event_key=key, strategy=arm, snapshot_utc=candidates[0]["snapshot"].isoformat(),
                    recorded_utc=now.isoformat(), event_start_utc=candidates[0]["start"].isoformat(),
                    status="PASS" if x is None else "OPEN")
                if x:
                    base.update(ticker=x["ticker"], model_probability=x["p"], book_probability=x["b"],
                        book_provider=x["provider"], ask_cents=x["ask"], assumed_fee_cents=FEE,
                        estimated_model_net_cents=x["model_net"], estimated_book_net_cents=x["book_net"],
                        original_decision=x["decision"])
                rows.append(base)
                seen.add((key, arm))
    return rows

def settle(rows, now, fetch, limit=35):
    """Resolve only the exact selected ticker after start + 3h. No inferred results."""
    pending = {}
    for x in rows:
        if x["status"] == "OPEN" and time(x["event_start_utc"]) + dt.timedelta(hours=3) <= now:
            pending.setdefault(x["ticker"], []).append(x)
    for ticker, entries in sorted(pending.items(),
            key=lambda kv: min(x["settlement_checked_utc"] for x in kv[1]))[:limit]:
        try:
            market = fetch(ticker)
            result = str(market.get("result", "")).lower()
            final = market.get("ticker") == ticker and market.get("status") == "finalized" and result in ("yes", "no")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            final = False
        for x in entries:
            x["settlement_checked_utc"] = now.isoformat()
            if final:
                x["status"], x["result"] = "SETTLED", result
                x["net_pnl_cents"] = round((100 if result == "yes" else 0)-float(x["ask_cents"])-FEE, 3)
    return rows

def summarize(rows, now):
    arms = {}
    for arm in ARMS:
        grp = [x for x in rows if x["strategy"] == arm]
        selected = [x for x in grp if x["status"] != "PASS"]
        settled = [x for x in selected if x["status"] == "SETTLED"]
        cost = sum(float(x["ask_cents"]) + FEE for x in settled)
        pnl = sum(float(x["net_pnl_cents"]) for x in settled)
        arms[arm] = {"events_observed": len(grp), "simulated_tickets": len(selected),
            "passed": len(grp)-len(selected), "open": len(selected)-len(settled),
            "settled": len(settled), "wins": sum(x["result"]=="yes" for x in settled),
            "pnl_cents": round(pnl,3), "settled_cost_cents": round(cost,3),
            "roi": round(pnl/cost,5) if cost else None}
    return {"generated_utc": now.isoformat(), "classification":"SHADOW_RESEARCH_ONLY",
        "one_contract_per_game_per_independent_arm": True, "assumed_fee_cents":FEE,
        "validated_edge":False, "primary_ledger_affected":False, "arms":arms,
        "warnings":["The same event may appear in several comparison arms; arms are not additive and samples are correlated.",
            "Actual executable fills, exchange fee exceptions, exact contract settlement rules and calibration remain unverified.",
            "Only finalized exact ticker outcomes count. No real exchange orders; no primary virtual balance changes."]}

def main():
    from paper_engine import market
    now = dt.datetime.now(dt.timezone.utc)
    reports = {}
    for prefix, filename in (("KXNFLGAME","nfl_experimental_forecasts.json"),
                             ("KXNBAGAME","nba_experimental_forecasts.json")):
        path = DOCS / filename
        if path.exists():
            reports[prefix] = json.loads(path.read_text(encoding="utf-8"))
    rows = settle(record(reports, load_rows(FILE), now), now, market)
    write_rows(FILE, rows)
    report = summarize(rows, now)
    (DOCS / "sports_shadow_report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print("Shadow research:", {k:(v["simulated_tickets"],v["settled"],v["pnl_cents"]) for k,v in report["arms"].items()})

if __name__ == "__main__":
    main()
