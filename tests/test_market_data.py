from datetime import datetime, timedelta, timezone

from reason.market_data import SECTORS, build_snapshot, prioritized_universe
from reason.paper import BENCHMARKS, PRIMARY


def test_universe_preserves_primary_benchmarks_and_priority_without_silent_sorting():
    result=prioritized_universe(holdings=['ZZZ'],active=['AAA'],discovery=[f'X{i}' for i in range(50)])
    assert result['symbols'][:len(PRIMARY)+len(BENCHMARKS)]==list(PRIMARY+BENCHMARKS)
    assert result['symbols'][9:11]==['ZZZ','AAA'] and len(result['symbols'])==30
    assert result['omitted_requested']


def test_snapshot_is_feed_labeled_and_reports_missing_symbols():
    now=datetime(2026,11,28,20,0,tzinfo=timezone.utc)
    bars=[]
    for i in range(80):
        close=100+i*.1
        bars.append({'t':(now-timedelta(minutes=5*(80-i))).isoformat(),'o':close,'h':close+.2,'l':close-.2,'c':close,'v':1000})
    payload={'bars':{'SPY':bars},'provider':'alpaca','feed':'iex','timeframe':'5Min','adjustment':'all','requested_symbols':['SPY','QQQ']}
    result=build_snapshot(payload,as_of=now)
    assert result['feed']=='iex' and result['consolidated'] is False
    assert result['regime']['state']=='bullish_trending' and result['missing_symbols']==['QQQ']
    assert len(SECTORS)==11
