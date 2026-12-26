"""python -m reason.replay raw.json (2023-11-01 to 2024-12-31 IEX daily OHLC)."""
import json
import sys
from .momentum import PAIRS, WEIGHT, STOP, TAKE, select


def replay(data, cost=.0011):
    dates = sorted(data["SPY"])
    if any(sorted(series) != dates for series in data.values()):
        raise ValueError("Unaligned sessions")
    sessions = [d for d in dates if d.startswith("2024-")]
    if len(sessions) != 252:
        raise ValueError("Expected complete 2024 calendar")
    for ticker, day, ratio in (("SQQQ","2024-11-07",5),("SDOW","2024-11-07",4),("SPXU","2024-04-10",5)):
        for d in dates:
            if d < day:
                data[ticker][d] = [x*ratio for x in data[ticker][d]]
    cash = 100000
    qty = trades = 0
    curves = {k:[cash] for k in [*PAIRS,"math"]}
    for day in sessions:
        i = dates.index(day)
        if not qty:
            symbol = select({k:[data[k][d][3] for d in dates[i-21:i]] for k in PAIRS})
            if symbol:
                entry = data[symbol][day][0]
                qty = int(WEIGHT*cash/(entry*1.002))
                cash -= qty*entry*(1+cost)
                trades += 1
        if qty:
            opening,high,low,close = data[symbol][day]
            # Stop first on ambiguous bars. Gap through a stop fills at the open.
            if low <= entry*STOP or high >= entry*TAKE:
                fill = min(opening,entry*STOP) if low <= entry*STOP else entry*TAKE
                cash += qty*fill*(1-cost)
                qty = 0
        curves["math"].append(cash + (qty*close if qty else 0))
        for k in PAIRS:
            curves[k].append(100000*data[k][day][3]/data[k][sessions[0]][0]/(1+cost))
    print("entries",trades)
    for k, values in curves.items():
        drawdown = min(v/max(values[:i+1])-1 for i,v in enumerate(values))
        print(k, f"{values[-1]/100000-1:.2%}", f"{drawdown:.2%}")


if __name__ == "__main__":
    with open(sys.argv[1]) as source:
        replay(json.load(source), float(sys.argv[2]) if len(sys.argv)>2 else .0011)
