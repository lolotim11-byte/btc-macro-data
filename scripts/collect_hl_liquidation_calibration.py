#!/usr/bin/env python3
"""Archive free Hyperliquid/LiqFlow inputs for future liquidation-model calibration."""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "btc_hl_liquidation_calibration.json"
UA = "btc-macro-data-calibration/1"

def request_json(url, *, method="GET", body=None, headers=None, retries=2):
    last = None
    headers = {"User-Agent": UA, **(headers or {})}
    payload = None if body is None else json.dumps(body).encode("utf-8")
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=payload, headers=headers, method=method)
            if payload is not None:
                req.add_header("Content-Type", "application/json")
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as exc:
            last = exc
            if attempt + 1 < retries:
                time.sleep(0.7)
    raise last

def hyperliquid_market():
    payload = request_json(
        "https://api.hyperliquid.xyz/info",
        method="POST",
        body={"type": "metaAndAssetCtxs"},
    )
    meta, ctx = payload
    idx = next(i for i, x in enumerate(meta["universe"]) if x["name"] == "BTC")
    row = ctx[idx]
    mark = float(row["markPx"])
    return {
        "mark": mark,
        "oi_btc": float(row["openInterest"]),
        "oi_usd": float(row["openInterest"]) * mark,
        "funding": float(row["funding"]),
    }

def taker_flow_latest():
    params = urllib.parse.urlencode({
        "base": "BTC",
        "venue": "hyperliquid",
        "range": "2d",
        "step": "1h",
        "type": "perp",
    })
    payload = request_json("https://swolecharts.com/api/series/taker-flow?" + params)
    t = payload.get("t") or []
    buy = payload.get("buy") or []
    sell = payload.get("sell") or []
    if not t or len(t) != len(buy) or len(t) != len(sell):
        raise ValueError("invalid taker-flow payload")
    for ts, b, s in reversed(list(zip(t, buy, sell))):
        if b is None or s is None:
            continue
        b = float(b); s = float(s)
        if b + s <= 0:
            continue
        return {
            "t": int(ts),
            "buy": b,
            "sell": s,
            "imbalance": (b - s) / (b + s),
        }
    raise ValueError("no taker-flow row")

def liqflow_snapshot():
    key = os.environ.get("LIQFLOW_API_KEY", "").strip()
    if not key:
        raise RuntimeError("LIQFLOW_API_KEY missing")
    headers = {"X-API-Key": key}
    urls = (
        "https://node.liqflow.app/api/coin/BTC/liq-levels",
        "https://liqflow.app/api/coins/BTC/liquidation-levels",
    )
    last = None
    for url in urls:
        try:
            payload = request_json(url, headers=headers)
            return {"endpoint": url, "payload": payload}
        except Exception as exc:
            last = exc
    raise last or RuntimeError("LiqFlow unavailable")

def read_history():
    if not OUT.exists():
        return []
    try:
        value = json.loads(OUT.read_text(encoding="utf-8"))
        return value if isinstance(value, list) else []
    except Exception:
        return []

def main():
    DATA.mkdir(parents=True, exist_ok=True)
    row = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "errors": {},
    }
    try:
        row["hyperliquid"] = hyperliquid_market()
    except Exception as exc:
        row["errors"]["hyperliquid"] = exc.__class__.__name__
    try:
        row["taker_flow"] = taker_flow_latest()
    except Exception as exc:
        row["errors"]["taker_flow"] = exc.__class__.__name__
    try:
        row["liqflow"] = liqflow_snapshot()
    except Exception as exc:
        row["errors"]["liqflow"] = exc.__class__.__name__

    history = read_history()
    history.append(row)
    # Keep ~1 year at a 4-hour cadence.
    history = history[-2200:]
    OUT.write_text(json.dumps(history, indent=2, sort_keys=True) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()
