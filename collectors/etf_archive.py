"""Archive public read-only ETF API observations; no credentials or trading data."""
import json
import math
from datetime import date
from pathlib import Path
from urllib.request import Request, urlopen

PATH = Path("data/btc_etf_daily.json")
URL = "https://btc-macro-cloudflare-api.onrender.com/api/v1/etfs"

def validate(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Missing ETF observations")
    result = {}
    for row in rows:
        day = date.fromisoformat(row["day"]).isoformat()
        if day > date.today().isoformat():
            raise ValueError("Future ETF observation")
        values = [row[k] for k in ("ibit", "total")]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values):
            raise ValueError("Invalid ETF flow")
        result[day] = dict(day=day, ibit=values[0], total=values[1])
    return result

def main():
    with urlopen(Request(URL, headers={"Accept": "application/json"}), timeout=120) as response:
        payload = json.load(response)
    if payload.get("source") != "SoSoValue" or payload.get("unit") != "million USD":
        raise ValueError("Unexpected ETF source or units")
    current = validate(payload["rows"])
    previous = validate(json.loads(PATH.read_text())["rows"]) if PATH.exists() else {}
    previous.update(current)
    rows = [previous[k] for k in sorted(previous)]
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps({"source":"SoSoValue","unit":"million USD","rows":rows}, indent=2)+"\n")

if __name__ == "__main__":
    main()
