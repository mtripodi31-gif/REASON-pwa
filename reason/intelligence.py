"""Deterministic, point-in-time market intelligence.

All calculations consume completed OHLCV bars only.  The module has no broker,
model, or database dependency, which makes every result replayable in tests.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from statistics import median, pstdev

CALCULATION_VERSION = "reason-intelligence-1"


def _time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("bar timestamps require a timezone")
    return parsed.astimezone(timezone.utc)


def completed_bars(bars, as_of: datetime, timeframe_seconds: int = 300):
    """Return validated bars whose entire interval ended by ``as_of``."""
    if as_of.tzinfo is None:
        raise ValueError("as_of requires a timezone")
    clean = []
    for raw in bars:
        start = _time(raw["t"])
        if (as_of.astimezone(timezone.utc) - start).total_seconds() < timeframe_seconds:
            continue
        bar = {"t": start.isoformat(), **{k: float(raw[k]) for k in ("o", "h", "l", "c", "v")}}
        if not all(math.isfinite(bar[k]) for k in ("o", "h", "l", "c", "v")):
            raise ValueError("bars must contain finite values")
        if min(bar["o"], bar["h"], bar["l"], bar["c"]) <= 0 or bar["v"] < 0:
            raise ValueError("invalid OHLCV bar")
        if bar["h"] < max(bar["o"], bar["c"]) or bar["l"] > min(bar["o"], bar["c"]):
            raise ValueError("inconsistent OHLC range")
        clean.append(bar)
    clean.sort(key=lambda b: b["t"])
    if len({b["t"] for b in clean}) != len(clean):
        raise ValueError("duplicate bar timestamp")
    return clean


def sma(values, period):
    return None if len(values) < period else sum(values[-period:]) / period


def ema_series(values, period):
    if len(values) < period:
        return []
    out = [sum(values[:period]) / period]
    alpha = 2 / (period + 1)
    for value in values[period:]:
        out.append(alpha * value + (1 - alpha) * out[-1])
    return out


def rsi(values, period=14):
    if len(values) < period + 1:
        return None
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(0.0, change) for change in changes]
    losses = [max(0.0, -change) for change in changes]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for gain, loss in zip(gains[period:], losses[period:]):
        avg_gain = ((period - 1) * avg_gain + gain) / period
        avg_loss = ((period - 1) * avg_loss + loss) / period
    if avg_loss == 0:
        return 100.0 if avg_gain else 50.0
    return 100 - 100 / (1 + avg_gain / avg_loss)


def macd(values, fast=12, slow=26, signal=9):
    if len(values) < slow + signal - 1:
        return None
    fast_values = ema_series(values, fast)
    slow_values = ema_series(values, slow)
    offset = slow - fast
    line = [fast_values[offset + i] - slow_values[i] for i in range(len(slow_values))]
    signal_values = ema_series(line, signal)
    return {"line": line[-1], "signal": signal_values[-1], "histogram": line[-1] - signal_values[-1]}


def atr(bars, period=14):
    if len(bars) < period + 1:
        return None
    ranges = []
    for previous, current in zip(bars, bars[1:]):
        ranges.append(max(current["h"] - current["l"], abs(current["h"] - previous["c"]), abs(current["l"] - previous["c"])))
    value = sum(ranges[:period]) / period
    for item in ranges[period:]:
        value = ((period - 1) * value + item) / period
    return value


def vwap(bars):
    volume = sum(bar["v"] for bar in bars)
    if not bars or volume <= 0:
        return None
    return sum(((bar["h"] + bar["l"] + bar["c"]) / 3) * bar["v"] for bar in bars) / volume


def _return(values, periods):
    return None if len(values) <= periods else values[-1] / values[-1 - periods] - 1


def analyze_symbol(symbol, bars, *, as_of, provider="alpaca", feed="iex", timeframe="5Min", timeframe_seconds=300):
    clean = completed_bars(bars, as_of, timeframe_seconds)
    closes = [bar["c"] for bar in clean]
    if not clean:
        return None
    atr14 = atr(clean)
    ema20_values = ema_series(closes, 20)
    ema50_values = ema_series(closes, 50)
    values = {
        "close": closes[-1], "sma20": sma(closes, 20), "sma50": sma(closes, 50),
        "ema20": ema20_values[-1] if ema20_values else None,
        "ema50": ema50_values[-1] if ema50_values else None,
        "rsi14": rsi(closes), "macd": macd(closes), "atr14": atr14,
        "atr_percent": atr14 / closes[-1] if atr14 else None, "vwap": vwap(clean),
        "return_1": _return(closes, 1), "return_5": _return(closes, 5),
        "return_20": _return(closes, 20),
        "high20": max((bar["h"] for bar in clean[-20:]), default=None) if len(clean) >= 20 else None,
        "low20": min((bar["l"] for bar in clean[-20:]), default=None) if len(clean) >= 20 else None,
        "volume": clean[-1]["v"],
        "relative_volume20": clean[-1]["v"] / median([b["v"] for b in clean[-20:-1]])
        if len(clean) >= 20 and median([b["v"] for b in clean[-20:-1]]) > 0 else None,
    }
    payload = {
        "kind": "deterministic_market_intelligence", "provider": provider, "feed": feed,
        "consolidated": False, "symbol": symbol, "timeframe": timeframe,
        "as_of": clean[-1]["t"], "fetched_at": as_of.astimezone(timezone.utc).isoformat(),
        "oldest_source_at": clean[0]["t"], "newest_source_at": clean[-1]["t"],
        "bar_count": len(clean), "completed_bars_only": True,
        "freshness_seconds": max(0, (as_of.astimezone(timezone.utc) - _time(clean[-1]["t"])).total_seconds() - timeframe_seconds),
        "calculation_version": CALCULATION_VERSION, "values": values,
        "limitations": [f"{feed.upper()} feed is not consolidated US market data"],
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    payload["id"] = f"intel:{symbol}:{hashlib.sha256(canonical.encode()).hexdigest()[:20]}"
    return payload


def tracked_breadth(items):
    ready = [item for item in items if item and item["values"].get("ema20") is not None]
    if not ready:
        return None
    above20 = sum(item["values"]["close"] > item["values"]["ema20"] for item in ready)
    ready50 = [item for item in ready if item["values"].get("ema50") is not None]
    return {"name": "tracked_universe_breadth", "count": len(ready), "above_ema20": above20 / len(ready),
            "above_ema50": (sum(item["values"]["close"] > item["values"]["ema50"] for item in ready50) / len(ready50)) if ready50 else None}


def classify_regime(benchmark, breadth=None):
    """Explainable conservative classifier; unavailable inputs stay explicit."""
    if not benchmark:
        return {"state": "unavailable", "version": CALCULATION_VERSION, "reasons": ["benchmark evidence unavailable"]}
    v = benchmark["values"]
    if any(v.get(key) is None for key in ("ema20", "ema50", "atr_percent", "return_5")):
        return {"state": "insufficient_history", "version": CALCULATION_VERSION, "reasons": ["indicator warm-up incomplete"]}
    bull = v["close"] > v["ema20"] > v["ema50"] and v["return_5"] > 0
    bear = v["close"] < v["ema20"] < v["ema50"] and v["return_5"] < 0
    state = "bullish_trending" if bull else "bearish_trending" if bear else "range_bound"
    if v.get("high20") and v["close"] >= v["high20"] and v["return_5"] > 0:
        state = "breakout"
    elif v.get("low20") and v["close"] <= v["low20"] and v["return_5"] < 0:
        state = "breakdown"
    volatility = "high" if v["atr_percent"] >= 0.03 else "normal"
    reasons = [f"close={v['close']:.4f}", f"ema20={v['ema20']:.4f}", f"ema50={v['ema50']:.4f}", f"return_5={v['return_5']:.6f}"]
    if breadth:
        reasons.append(f"tracked_above_ema20={breadth['above_ema20']:.4f}")
    return {"state": state, "volatility": volatility, "version": CALCULATION_VERSION, "reasons": reasons}


def realized_volatility(values, annualization=252):
    if len(values) < 3:
        return None
    returns = [math.log(values[i] / values[i - 1]) for i in range(1, len(values))]
    return pstdev(returns) * math.sqrt(annualization)
