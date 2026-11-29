import pytest

from reason.analytics import benchmark_comparison, maximum_drawdown, performance, replay_as_of


def test_drawdown_and_return_metrics():
    values=[100,110,88,99]
    result=performance(values)
    assert result['cumulative_return']==pytest.approx(-.01)
    assert result['maximum_drawdown']==pytest.approx(-.2)
    assert result['periods']==3 and result['win_rate']==pytest.approx(2/3)


def test_insufficient_or_flat_samples_do_not_invent_ratios():
    assert performance([100])['sharpe'] is None
    flat=performance([100,100,100])
    assert flat['sharpe'] is None and flat['sortino'] is None
    assert maximum_drawdown([])==0


def test_benchmarks_align_matching_periods_and_replay_has_hard_cutoff():
    result=benchmark_comparison([100,102,104],{'SPY':[200,201,202,203]})
    assert result['benchmarks']['SPY']['aligned_observations']==3
    assert result['benchmarks']['SPY']['relative_return'] is not None
    records=[{'at':'2026-01-01T00:00:00Z','v':1},{'at':'2026-01-03T00:00:00Z','v':2}]
    assert replay_as_of(records,'2026-01-02T00:00:00Z')==records[:1]
