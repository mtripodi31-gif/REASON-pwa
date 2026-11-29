import pytest

from reason.risk import RiskPolicy, analyze_targets


def test_leveraged_inverse_exposure_nets_by_underlying():
    result=analyze_targets({'TQQQ':.2,'SQQQ':.1,'SPY':.2},equity=100000)
    assert result['gross_exposure']==pytest.approx(.5)
    assert result['effective_by_underlying']['NASDAQ100']==pytest.approx(.3)
    assert result['effective_gross_exposure']==pytest.approx(.5)
    assert not result['blocks'] and result['policy_configured'] is False


def test_mandatory_cash_only_rule_and_optional_controls():
    result=analyze_targets({'SPY':.7,'QQQ':.5},equity=100000)
    assert 'cash-only targets exceed 100% gross exposure' in result['blocks']
    policy=RiskPolicy(max_position_weight=.4,max_spread_bps=20,max_evidence_age_seconds=60)
    result=analyze_targets({'SPY':.5},equity=100000,quotes={'SPY':{'bid':99,'ask':101,'age_seconds':90}},policy=policy)
    assert result['policy_configured'] and len(result['blocks'])==3


def test_invalid_direct_short_and_crossed_quote_fail_closed():
    with pytest.raises(ValueError):analyze_targets({'SPY':-.1},equity=100000)
    result=analyze_targets({'SPY':.1},equity=100000,quotes={'SPY':{'bid':101,'ask':100}})
    assert result['blocks']==['SPY quote is invalid or crossed']
