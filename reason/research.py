"""Offline comparison only. Input is a directory of Yahoo chart 1d JSON responses."""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from statistics import stdev
import sys
from .momentum import PAIRS

UNIVERSE = tuple(PAIRS) + tuple(x for pair in PAIRS.values() for x in pair)
RULES = ("SPY", "DIA", "QQQ", "trend", "relative", "volatility", "matched_long")


def read(root):
    prices = {}
    for symbol in UNIVERSE:
        chart = json.loads((Path(root)/f"{symbol}.json").read_text())["chart"]["result"][0]
        if chart["meta"]["symbol"] != symbol:
            raise ValueError("Wrong ticker")
        quote = chart["indicators"]["quote"][0]
        adjusted = chart["indicators"]["adjclose"][0]["adjclose"]
        rows = {}
        for ts,o,c,a in zip(chart["timestamp"], quote["open"], quote["close"], adjusted, strict=True):
            day = datetime.fromtimestamp(ts,timezone.utc).date().isoformat()
            if not "2017" <= day < "2026":
                continue
            if day in rows or not all(x and math.isfinite(x) and x>0 for x in (o,c,a)):
                raise ValueError(f"Bad data {symbol} {day}")
            rows[day] = (o*a/c,a)
        if prices and rows.keys()!=prices["SPY"].keys():
            raise ValueError(f"Missing sessions for {symbol}")
        prices[symbol]=rows
    return prices


def target(rule,history):
    if rule in PAIRS:
        return rule,1.
    if rule=="trend":
        spy=history["SPY"]
        return ("SPY",1.) if spy[-1]>sum(spy[-200:])/200 else (None,0.)
    if rule=="relative":
        strength,symbol=max((history[s][-1]/history[s][-64]-1,s) for s in UNIVERSE[3:])
        return (symbol,.75) if strength>0 else (None,0.)
    if rule in ("volatility","matched_long"):
        q=history["QQQ"]
        r=[b/a-1 for a,b in zip(q[-21:-1],q[-20:])]
        vol=stdev(r)*math.sqrt(252)
        symbol="TQQQ" if rule=="matched_long" or q[-1]>sum(q[-100:])/100 else "SQQQ"
        return symbol,min(.85,.30/(3*max(vol,.01)))
    raise ValueError(rule)


def run(data, start, end, rule, cost=.0011):
    days=sorted(data["SPY"])
    cash=peak=100000.
    drawdown=0.
    holdings={}
    daily=[]
    fills=0
    for i,day in enumerate(days):
        if not start <= day < end:
            continue
        if i<200:
            raise ValueError("Missing warmup")
        if not daily or (rule not in PAIRS and day[:7]!=days[i-1][:7]):
            history={s:[data[s][d][1] for d in days[i-200:i]] for s in UNIVERSE}
            chosen,weight=target(rule,history)
            # Adjusted units represent reinvested dividends. Integer order sizing is approximate.
            capital=cash+sum(n*data[s][day][0] for s,n in holdings.items())
            for s,n in list(holdings.items()):
                opening=data[s][day][0]
                sell=n if s!=chosen else max(0,n-int(weight*capital/opening))
                if sell:
                    cash+=sell*opening*(1-cost)
                    holdings[s]-=sell
                    fills+=1
            if chosen:
                opening=data[chosen][day][0]
                buy=min(int(cash/(opening*(1+cost))),int(weight*capital/opening)-holdings.get(chosen,0))
                if buy>0:
                    holdings[chosen]=holdings.get(chosen,0)+buy
                    cash-=buy*opening*(1+cost)
                    fills+=1
        value=cash+sum(n*data[s][day][1] for s,n in holdings.items())
        daily.append((day,value/(daily[-1][2] if daily else 100000)-1,value))
        peak=max(peak,value)
        drawdown=min(drawdown,value/peak-1)
    return daily,drawdown,fills


if __name__=="__main__":
    data=read(sys.argv[1])
    for start,end in [("2018","2025"),("2025","2026")]:
        for rule in RULES:
            rows,dd,fills=run(data,start,end,rule)
            years=(datetime.fromisoformat(end+"-01-01")-datetime.fromisoformat(start+"-01-01")).days/365.25
            total=rows[-1][2]/100000
            print(start,rule,len(rows),f"{total-1:.2%}",f"{total**(1/years)-1:.2%}",f"{dd:.2%}",fills)
