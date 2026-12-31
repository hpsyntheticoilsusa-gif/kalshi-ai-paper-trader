"""Bounded, read-only category discovery and research queue; never submits forecasts."""
import csv, datetime as dt, json, math, pathlib, time, urllib.parse, urllib.request
from collections import Counter, defaultdict

ROOT = pathlib.Path(__file__).parent
BASE = "https://external-api.kalshi.com/trade-api/v2"
CAP = 30
MAX_SECONDS = 100

def get(path, params):
    url = BASE + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "PaperResearchScanner/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.load(response)

def number(x):
    try:
        val = float(x)
        return val if math.isfinite(val) else None
    except (ValueError, TypeError):
        return None

def series_key(row):
    return str(row.get("event_ticker") or "").split("-", 1)[0]

def catalog_map(payload):
    rows = payload.get("series")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Series catalog empty or invalid")
    return {r["ticker"]: r for r in rows if isinstance(r, dict) and r.get("ticker")}

def label(key, catalog):
    return catalog.get(key, {}).get("category") or "Unclassified"

def select_series(catalog, existing, hour, cap=CAP):
    """Alternate a high-volume known series and an unseen catalog series per primary category."""
    groups = defaultdict(list)
    vol = defaultdict(float)
    for row in existing:
        vol[series_key(row)] += number(row.get("volume_24h")) or 0
    for key in catalog:
        groups[label(key, catalog)].append(key)
    cats = sorted(groups)
    if not cats:
        return []
    offset = hour % len(cats)
    cats = cats[offset:] + cats[:offset]
    lists = []
    for cat in cats:
        group = sorted(groups[cat])
        known = sorted((k for k in group if vol[k] > 0), key=lambda k: (-vol[k], k))
        unseen = [k for k in group if vol[k] == 0]
        # A rotating unseen family prevents the highest-volume sports from monopolizing every scan.
        if unseen:
            i = hour % len(unseen)
            unseen = unseen[i:] + unseen[:i]
        picks = []
        if known:
            picks.append(known[0])
        if unseen:
            picks.append(unseen[0])
        if not known and len(unseen) > 1:
            picks.append(unseen[1])
        if not unseen and len(known) > 1:
            picks.append(known[1 + hour % (len(known)-1)])
        lists.append(picks)
    return [p[i] for i in range(2) for p in lists if len(p) > i][:cap]

def normalize(raw):
    def price(k):
        dollars = number(raw.get(k + "_dollars"))
        return dollars * 100 if dollars is not None else number(raw.get(k))
    ya, yb, na, nb = [price(k) for k in ("yes_ask", "yes_bid", "no_ask", "no_bid")]
    if ya is None and nb is not None:
        ya = 100 - nb
    if na is None and yb is not None:
        na = 100 - yb
    vol = number(raw.get("volume_24h_fp") or raw.get("volume_24h") or 0)
    if None in (ya, yb, na, vol) or not raw.get("ticker") or not raw.get("event_ticker"):
        return None
    if not (1 <= ya <= 99 and 1 <= na <= 99 and 0 <= ya-yb <= 8.000001 and vol >= 100):
        return None
    return dict(ticker=raw["ticker"], event_ticker=raw["event_ticker"], title=raw.get("title",""),
        yes_ask_cents=round(ya,3), no_ask_cents=round(na,3), spread_cents=round(ya-yb,3),
        volume_24h=vol, close_time=raw.get("close_time",""))

def path(key, cat):
    if key in ("KXNFLGAME", "KXNBAGAME"):
        return "SPORTS_WINNER_RESEARCH_AVAILABLE_NOT_VALIDATED"
    if "weather" in cat.lower() or "climate" in cat.lower():
        return "WEATHER_RESEARCH_PARTIAL_EXACT_MAPPING_REQUIRED"
    return "NO_AUTOMATED_PROBABILITY_MODEL"

def close_time(row):
    try:
        parsed = dt.datetime.fromisoformat(row["close_time"].replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None

def research_queue(rows, catalog, now, per_category=4):
    """Choose multiple distinct families per category; rank close-soon and then volume."""
    groups = defaultdict(list)
    for row in rows:
        close = close_time(row)
        if close is None or close <= now:
            continue
        key = series_key(row)
        cat = label(key, catalog)
        groups[cat].append((row, key, close))
    out = {}
    for cat, group in sorted(groups.items()):
        group.sort(key=lambda x: (x[2] > now + dt.timedelta(days=2), -(number(x[0].get("volume_24h")) or 0), x[2], x[0]["ticker"]))
        chosen, seen = [], set()
        for row,key,close in group:
            if not key or key in seen:
                continue
            seen.add(key)
            info = catalog.get(key, {})
            chosen.append({**row, "series_ticker": key, "category": cat,
                "research_path": path(key, cat), "settlement_sources": info.get("settlement_sources") or [],
                "status": "RESEARCH_QUEUE_ONLY", "probability": None})
            if len(chosen) >= per_category:
                break
        out[cat] = chosen
    return out

def run(existing, status, fetch=get, now=None, cap=CAP, time_budget=MAX_SECONDS):
    now = now or dt.datetime.now(dt.timezone.utc)
    start = time.monotonic()
    errors = []
    try:
        catalog = catalog_map(fetch("/series", {}))
        if not catalog:
            raise ValueError("No valid catalog tickers")
        catalog_status = "OK"
    except Exception as e:
        catalog, catalog_status = {}, "UNAVAILABLE"
        errors.append("catalog: " + str(e)[:180])
    rows = {r["ticker"]: dict(r) for r in existing if r.get("ticker")}
    original_keys = set(rows)
    selected = select_series(catalog, existing, int(now.timestamp()//3600), cap)
    audits = []
    for key in selected:
        if time.monotonic() - start > time_budget:
            errors.append("Series scan time budget reached")
            break
        cat = label(key, catalog)
        try:
            payload = fetch("/markets", {"status": "open", "mve_filter": "exclude", "series_ticker": key, "limit": 1000})
            raw = payload["markets"]
            if not isinstance(raw, list):
                raise ValueError("invalid markets array")
            matched = [r for r in raw if series_key(r) == key]
            new = 0
            for m in matched:
                row = normalize(m)
                if row and row["ticker"] not in rows:
                    rows[row["ticker"]] = row
                    new += 1
            audits.append({"series_ticker": key, "category": cat, "open_rows_returned": len(raw),
                "matched_rows": len(matched), "additional_screened_rows": new,
                "status": "PARTIAL" if payload.get("cursor") else "EXHAUSTED"})
        except Exception as e:
            audits.append({"series_ticker": key, "category": cat, "status": "ERROR", "reason": str(e)[:180]})
        time.sleep(0.15)
    counts = Counter(label(series_key(row), catalog) for row in rows.values())
    model_paths = Counter(path(series_key(row), label(series_key(row), catalog)) for row in rows.values())
    represented = {series_key(row) for row in rows.values() if series_key(row)}
    return {"generated_utc": now.isoformat(), "scope": "Supplemental research discovery only; no forecasts, no tickets. Catalog includes inactive series; not a count of open series. Single targeted page per selected series; not exhaustive.",
        "catalog_status": catalog_status, "catalog_series": len(catalog),
        "catalog_categories": dict(Counter(label(k,catalog) for k in catalog)),
        "series_categories": {k: label(k,catalog) for k in represented if k in catalog},
        "base_scanned": status.get("fetched"), "base_discovery_incomplete": status.get("more_pages_possible"),
        "base_screened": len(original_keys), "targeted_series_selected": len(selected),
        "targeted_series_attempted": len(audits), "additional_screened": len(rows)-len(original_keys),
        "combined_screened": len(rows), "screened_by_category": dict(counts), "research_paths": dict(model_paths),
        "targeted_series": audits,
        "research_queue": research_queue(list(rows.values()), catalog, now), "errors": errors}

def main():
    with (ROOT/"data/latest_markets.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    status=json.loads((ROOT/"data/status.json").read_text(encoding="utf-8"))
    report=run(rows,status)
    (ROOT/"docs/market_breadth.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    page=ROOT/"docs/index.html"
    section='<section class="tile" style="margin:16px 0"><h2>Market coverage and research queue</h2><p>Category-balanced discovery: official series metadata, targeted searches and the gaps in probability models. Research only, not picks.</p><p><a href="./market_breadth.json">Read current coverage and candidate queue (JSON)</a></p></section>'
    page.write_text(page.read_text(encoding="utf-8").replace("</body></html>",section+"</body></html>"),encoding="utf-8")
    print("Market breadth:",report["catalog_status"],"targeted attempts",report["targeted_series_attempted"],"additional screen passes",report["additional_screened"])

if __name__ == "__main__":
    main()
