"""One portfolio-wide, flat-only momentum sleeve. No external model."""
from datetime import timedelta
from math import isfinite
from zoneinfo import ZoneInfo

PAIRS = {"SPY": ("UPRO","SPXU"), "QQQ": ("TQQQ","SQQQ"), "DIA": ("UDOW","SDOW")}
WEIGHT, STOP, TAKE = .75, .94, 1.12


def select(history):
    candidates = []
    for index, pair in PAIRS.items():
        closes = history[index][-21:]
        if len(closes) != 21 or not all(isfinite(x) and x > 0 for x in closes):
            raise ValueError("Incomplete benchmark series")
        fast = closes[-1] / closes[-6] - 1
        slow = closes[-1] / closes[0] - 1
        if fast * slow > 0 and abs(slow) >= .02:
            candidates.append((abs(fast + slow), pair[int(slow < 0)]))
    return max(candidates)[1] if candidates else None


def signal(broker, now):
    day = now.astimezone(ZoneInfo("America/New_York")).date()
    start = (day - timedelta(days=45)).isoformat()
    end = day.isoformat()
    dates = [x["date"] for x in broker.calendar(start, end)]
    if not dates or dates[-1] != end or len(dates) < 22:
        raise ValueError("Missing market sessions")
    bars = broker.bars(PAIRS, timeframe="1Day", start=start, end=end, adjustment="split")["bars"]
    history = {}
    for index in PAIRS:
        close = {x["t"][:10]: float(x["c"]) for x in bars[index]}
        history[index] = [close[d] for d in dates[-22:-1]]
    return end, select(history), {k: v[-1] / v[0] - 1 for k,v in history.items()}
