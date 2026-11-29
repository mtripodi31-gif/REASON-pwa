from datetime import datetime, timedelta, timezone

import pytest

from reason.intelligence import analyze_symbol, classify_regime, completed_bars, rsi, tracked_breadth, vwap


NOW = datetime(2026, 11, 28, 20, 0, tzinfo=timezone.utc)


def bars(count=80, start=100.0):
    result=[]
    for i in range(count):
        close=start+i*.25
        result.append({'t':(NOW-timedelta(minutes=5*(count-i))).isoformat(),'o':close-.1,'h':close+.2,'l':close-.2,'c':close,'v':1000+i*10})
    return result


def test_completed_bars_excludes_incomplete_and_future_without_lookahead():
    data=bars(3)+[{'t':(NOW-timedelta(seconds=120)).isoformat(),'o':1,'h':1,'l':1,'c':1,'v':1},
                  {'t':(NOW+timedelta(minutes=5)).isoformat(),'o':1,'h':1,'l':1,'c':1,'v':1}]
    assert len(completed_bars(data,NOW,300))==3


def test_known_indicator_properties_and_provenance():
    item=analyze_symbol('SPY',bars(),as_of=NOW)
    assert item['provider']=='alpaca' and item['feed']=='iex' and item['consolidated'] is False
    assert item['completed_bars_only'] is True and item['bar_count']==80
    assert item['values']['rsi14']==100
    assert item['values']['ema20']>item['values']['ema50']
    assert item['values']['atr14']>0 and item['id'].startswith('intel:SPY:')
    changed=bars();changed[-1]['v']+=1
    assert analyze_symbol('SPY',changed,as_of=NOW)['id']!=item['id']


def test_warmup_returns_unavailable_not_fabricated_zero():
    item=analyze_symbol('SPY',bars(10),as_of=NOW)
    assert item['values']['rsi14'] is None and item['values']['ema20'] is None and item['values']['atr14'] is None
    assert rsi([1,1,1],14) is None


def test_vwap_and_invalid_bar_validation():
    sample=[{'h':11,'l':9,'c':10,'v':2},{'h':22,'l':18,'c':20,'v':1}]
    assert vwap(sample)==pytest.approx(40/3)
    invalid=bars(2);invalid[0]['h']=invalid[0]['c']-1
    with pytest.raises(ValueError):completed_bars(invalid,NOW)


def test_breadth_and_regime_are_explainable_and_versioned():
    spy=analyze_symbol('SPY',bars(),as_of=NOW)
    qqq=analyze_symbol('QQQ',bars(start=200),as_of=NOW)
    breadth=tracked_breadth([spy,qqq,None])
    assert breadth['count']==2 and breadth['above_ema20']==1
    regime=classify_regime(spy,breadth)
    assert regime['state']=='bullish_trending' and regime['version'] and len(regime['reasons'])>=4
