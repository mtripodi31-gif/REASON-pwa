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
