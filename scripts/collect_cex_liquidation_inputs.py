#!/usr/bin/env python3
"""Collect public BTC CEX inputs for the read-only liquidation dashboard."""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "btc_cex_liquidation_inputs.json"
OKX_HISTORY = DATA / "btc_okx_oi_history.json"
PERIOD_MS = 4 * 60 * 60 * 1000
UA = "btc-macro-data-readonly/1"

def get_json(base, path, params, retries=2):
    url = base + path + "?" + urllib.parse.urlencode(params)
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as exc:
            last = exc
            if attempt + 1 < retries:
                time.sleep(0.5)
    raise last

def fetch_binance():
    base = "https://fapi.binance.com"
    oi = get_json(base, "/futures/data/openInterestHist",
                  {"symbol":"BTCUSDT","period":"4h","limit":180})
    candles = get_json(base, "/fapi/v1/klines",
                       {"symbol":"BTCUSDT","interval":"4h","limit":182})
    if not isinstance(oi, list) or not isinstance(candles, list):
        raise ValueError("unexpected Binance payload")
    return {
        "oi": [{"t":int(x["timestamp"]),"v":float(x["sumOpenInterest"])} for x in oi],
        "candles": [{"t":int(x[0])+PERIOD_MS,"h":float(x[2]),"l":float(x[3]),"c":float(x[4])}
                    for x in candles],
    }

def fetch_bybit():
    bases = ("https://api.bybit.com", "https://api.bytick.com")
    last = None
    for base in bases:
        try:
            oi = get_json(base, "/v5/market/open-interest",
                          {"category":"linear","symbol":"BTCUSDT","intervalTime":"4h","limit":180})
            candles = get_json(base, "/v5/market/kline",
                               {"category":"linear","symbol":"BTCUSDT","interval":"240","limit":182})
            if oi.get("retCode") != 0 or candles.get("retCode") != 0:
                raise ValueError("Bybit API")
            return {
                "oi": [{"t":int(x["timestamp"]),"v":float(x["openInterest"])}
                       for x in oi["result"]["list"]],
                "candles": [{"t":int(x[0])+PERIOD_MS,"h":float(x[2]),"l":float(x[3]),"c":float(x[4])}
                            for x in candles["result"]["list"]],
            }
        except Exception as exc:
            last = exc
    raise last

def fetch_okx():
    base = "https://www.okx.com"
    oi = get_json(base, "/api/v5/public/open-interest",
                  {"instType":"SWAP","instId":"BTC-USDT-SWAP"})
    candles = get_json(base, "/api/v5/market/candles",
                       {"instId":"BTC-USDT-SWAP","bar":"4H","limit":3})
    if oi.get("code") != "0" or not oi.get("data") or candles.get("code") != "0":
        raise ValueError("OKX API")
    row = oi["data"][0]
    completed = next((x for x in candles.get("data",[]) if len(x) >= 9 and x[8] == "1"), None)
    snap = {
        "t": int(row["ts"]),
        "oi_btc": float(row["oiCcy"]),
        "oi_usd": float(row["oiUsd"]),
    }
    if completed:
        snap["candle"] = {
            "t": int(completed[0]) + PERIOD_MS,
            "h": float(completed[2]),
            "l": float(completed[3]),
            "c": float(completed[4]),
        }
    return snap

def read_list(path):
    if not path.exists():
        return []
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, list) else []
    except Exception:
        return []

def main():
    DATA.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()
    result = {"updated_at": now, "sources": {}, "errors": {}}

    for name, loader in (("Binance", fetch_binance), ("Bybit", fetch_bybit)):
        try:
            result["sources"][name] = loader()
        except Exception as exc:
            result["errors"][name] = exc.__class__.__name__

    try:
        okx = fetch_okx()
        result["okx_current"] = okx
        history = read_list(OKX_HISTORY)
        history.append(okx)
        dedup = {int(x["t"]): x for x in history if isinstance(x, dict) and "t" in x}
        history = [dedup[k] for k in sorted(dedup)][-540:]
        OKX_HISTORY.write_text(json.dumps(history, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except Exception as exc:
        result["errors"]["OKX"] = exc.__class__.__name__

    OUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()
