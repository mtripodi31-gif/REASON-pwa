from datetime import date,timedelta
from reason.research import UNIVERSE, run


def test_monthly_decision_excludes_same_day_close():
    days=[(date(2019,1,1)+timedelta(days=i)).isoformat() for i in range(367)]
    data={s:{d:(100.,100.) for d in days} for s in UNIVERSE}
    data["SPY"]["2019-12-31"]=(100.,101.)
    data["SPY"]["2020-01-01"]=(100.,50.)
    rows,dd,fills=run(data,"2020","2021","trend")
    assert fills==1 and rows[0][1]<-.49 and dd<-.49
    assert rows[0][2]>0


def test_matched_long_keeps_gross_target_in_both_regimes():
    from reason.research import target
    for direction in (1,-1):
        history={"QQQ":[200+direction*i for i in range(100)]}
        symbol,weight=target("volatility",history)
        assert symbol==("TQQQ" if direction==1 else "SQQQ")
        assert target("matched_long",history)==("TQQQ",weight)
