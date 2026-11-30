#!/usr/bin/env python3
"""Collect live BTC option exposure across Deribit inverse BTC + linear BTC_USDC."""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite, log, sqrt, exp, erf, pi
from pathlib import Path
import json
import requests

OUT=Path("data/btc_options_v2.json")

def number(value):
    v=float(value)
    if not isfinite(v):
        raise ValueError("non finite")
    return v

def deribit(method, **params):
    r=requests.get("https://www.deribit.com/api/v2/public/"+method,params=params,timeout=25)
    r.raise_for_status()
    payload=r.json()
    if "error" in payload:
        raise ValueError("Deribit API error")
    return payload["result"]

def snapshot():
    now=datetime.now(timezone.utc)
    spot=number(deribit("get_index_price",index_name="btc_usd")["index_price"])
    inverse=deribit("get_book_summary_by_currency",currency="BTC",kind="option")
    linear=deribit("get_book_summary_by_currency",currency="USDC",kind="option")

    rows=[("inverse",x) for x in inverse]
    rows.extend(("linear",x) for x in linear if str(x.get("instrument_name","")).startswith("BTC_USDC-"))

    dex=gex=total=used=0.0
    dex_calls=dex_puts=dex_gross=0.0
    gex_calls=gex_puts=gex_gross=0.0
    count=0
    strikes={}
    by_scope={"inverse":{"contracts":0,"oi":0.0},"linear":{"contracts":0,"oi":0.0}}

    for scope,row in rows:
        try:
            parts=str(row["instrument_name"]).split("-")
            if len(parts)!=4 or parts[-1] not in ("C","P"):
                continue
            if scope=="inverse" and parts[0]!="BTC":
                continue
            if scope=="linear" and parts[0]!="BTC_USDC":
                continue

            oi=number(row["open_interest"])
            if oi<=0:
                continue
            total+=oi

            expiry=datetime.strptime(parts[1],"%d%b%y").replace(hour=8,tzinfo=timezone.utc)
            t=(expiry-now).total_seconds()/(365.25*86400)
            k=number(parts[2])
            vol=number(row["mark_iv"])/100
            fwd=number(row["underlying_price"])
            if min(t,k,vol,fwd,spot)<=0:
                continue

            d1=(log(fwd/k)+0.5*vol*vol*t)/(vol*sqrt(t))
            delta=0.5*(1+erf(d1/sqrt(2)))
            if parts[-1]=="P":
                delta-=1
            gamma=exp(-0.5*d1*d1)/(sqrt(2*pi)*fwd*vol*sqrt(t))

            delta_usd=delta*oi*spot
            dex+=delta_usd
            dex_gross+=abs(delta_usd)
            if parts[-1]=="C":
                dex_calls+=delta_usd
            else:
                dex_puts+=delta_usd
            contribution=(1 if parts[-1]=="C" else -1)*gamma*oi*spot*spot*.01
            gex+=contribution
            gex_gross+=abs(contribution)
            if parts[-1]=="C":
                gex_calls+=contribution
            else:
                gex_puts+=contribution
            strikes[k]=strikes.get(k,0.0)+contribution
            used+=oi
            count+=1
            by_scope[scope]["contracts"]+=1
            by_scope[scope]["oi"]+=oi
        except (ValueError,TypeError,KeyError,OverflowError,ZeroDivisionError):
            continue

    if not total or not used or used/total<.95:
        raise ValueError("Insufficient BTC option coverage")

    return {
        "timestamp":now.isoformat(),
        "day":now.date().isoformat(),
        "spot":spot,
        "dex":dex,
        "dex_net":dex,
        "dex_gross":dex_gross,
        "dex_calls":dex_calls,
        "dex_puts":dex_puts,
        "gex":gex,
        "gex_net":gex,
        "gex_gross":gex_gross,
        "gex_calls":gex_calls,
        "gex_puts":gex_puts,
        "coverage":used/total,
        "contracts":count,
        "scope":"BTC inverse + BTC_USDC linear",
        "method_version":2,
        "by_scope":by_scope,
        "gex_strikes":[{"strike":k,"gex":v} for k,v in sorted(strikes.items())],
    }

def main():
    rows=[]
    if OUT.exists():
        try:
            value=json.loads(OUT.read_text(encoding="utf-8"))
            if isinstance(value,list):
                rows=value
        except Exception:
            pass
    rows.append(snapshot())
    # Keep about one year at a 4-hour cadence.
    rows=rows[-2200:]
    OUT.parent.mkdir(parents=True,exist_ok=True)
    tmp=OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    tmp.replace(OUT)

if __name__=="__main__":
    main()
