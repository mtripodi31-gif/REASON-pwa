"""Bounded universe selection and deterministic intelligence snapshot assembly."""
from __future__ import annotations

from .intelligence import analyze_symbol, classify_regime, tracked_breadth
from .paper import BENCHMARKS, PRIMARY

SECTORS = ("XLK", "XLF", "XLE", "XLV", "XLI", "XLY", "XLP", "XLU", "XLB", "XLRE", "XLC")


def prioritized_universe(*, holdings=(), active=(), discovery=(), limit=30):
    if limit < len(PRIMARY) + len(BENCHMARKS):
        raise ValueError("universe limit cannot exclude primary instruments or benchmarks")
    result = []
    for symbol in (*PRIMARY, *BENCHMARKS, *holdings, *active, *SECTORS, *discovery):
        symbol = str(symbol).upper().strip()
        if symbol and symbol not in result:
            result.append(symbol)
        if len(result) == limit:
            break
    requested = set(map(str.upper, (*holdings, *active, *discovery)))
    return {"symbols": result, "omitted_requested": sorted(requested - set(result)), "limit": limit}


def build_snapshot(bar_payload, *, as_of, benchmark="SPY", timeframe_seconds=300):
    items = []
    for symbol, bars in sorted((bar_payload.get("bars") or {}).items()):
        item = analyze_symbol(symbol, bars, as_of=as_of, provider=bar_payload.get("provider", "alpaca"),
            feed=bar_payload.get("feed", "iex"), timeframe=bar_payload.get("timeframe", "5Min"),
            timeframe_seconds=timeframe_seconds)
        if item:
            items.append(item)
    breadth = tracked_breadth(items)
    by_symbol = {item["symbol"]: item for item in items}
    return {"schema_version": "reason.intelligence.v1", "as_of": as_of.isoformat(),
            "provider": bar_payload.get("provider", "alpaca"), "feed": bar_payload.get("feed", "iex"),
            "consolidated": False, "adjustment": bar_payload.get("adjustment"), "evidence": items,
            "tracked_universe_breadth": breadth, "regime": classify_regime(by_symbol.get(benchmark), breadth),
            "missing_symbols": sorted(set(bar_payload.get("requested_symbols", [])) - set(by_symbol))}
