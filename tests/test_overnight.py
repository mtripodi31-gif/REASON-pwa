"""In-memory next-session acceptance. No real accounts, auth providers or external I/O."""
import copy
from datetime import datetime, timedelta, timezone
import socket
from fastapi.testclient import TestClient

from reason.cloud import Settings, create_app
from reason.paper import ExecutionWorker
from test_cloud import AtomicStore, AUTH, Broker, Market


def test_overnight_position_and_working_protection(monkeypatch):
    def forbidden(*args,**kwargs):
        raise AssertionError("Forbidden external action")
    monkeypatch.setattr(socket.socket,"connect",forbidden)
    monkeypatch.setenv("REASON_MOMENTUM","0")
    now=datetime.now(timezone.utc)
    prior=now-timedelta(days=1)
    while prior.weekday()>=5:
        prior-=timedelta(days=1)
    position=dict(symbol="TQQQ",qty="10",market_value="1000",avg_entry_price="96",side="long")
    protective=dict(id="fixture-exit",client_order_id="reason-overnight",symbol="TQQQ",qty="10",
                    side="sell",order_class="oco",type="limit",limit_price="115",time_in_force="gtc",
                    status="accepted",submitted_at=prior.isoformat(),filled_qty="0")
    snap=Broker().snapshot()
    snap.update(positions=[position],orders=[protective])
    snap["account"]["cash"]="99000"
    initial=copy.deepcopy(snap)

    class Reader(Broker):
        def snapshot(self):
            return copy.deepcopy(snap)

    class WorkerFixture(Market):
        settings=type("Fixture",(),dict(account_id="paper-account",feed="iex",execution_enabled=False))()
        def snapshot(self):
            return snap["account"],snap["positions"],snap["orders"]
        def clock(self):
            return {"is_open":True}
        def recent_orders(self):
            return [protective]
        submit=cancel=forbidden

    cfg=Settings("fixture","owner@example.com","public-test","app",alpaca_account="paper-account")
    store=AtomicStore()
    def verify(token):
        return dict(uid="owner",email="owner@example.com",email_verified=True,firebase={"sign_in_provider":"google.com"})
    worker=ExecutionWorker(store,WorkerFixture())
    app=create_app(cfg,store,verify,Reader(),Market())
    read=dict(schema_version="reason.read.v1",mode="paper",card_id="read-open",symbol="UPRO",
              weight_pct=20,generated_at=now.isoformat(),expires_at=(now+timedelta(hours=2)).isoformat(),
              assessment="Fixture only")
    with TestClient(app) as c:
        for path in ("/","/cloud.js","/sw.js","/api/config","/healthz"):
            res=c.get(path)
            assert res.status_code==200 and "fixture-exit" not in res.text and "paper-account" not in res.text
        for path in ("/api/me","/api/status","/api/packet","/api/refresh","/api/cards"):
            res=c.get(path) if path in ("/api/me","/api/status") else c.post(path,json=read)
            assert res.status_code==401 and "fixture-exit" not in res.text and "paper-account" not in res.text
        assert not store.data
        def post(card):
            return c.post("/api/cards",headers=AUTH,json=card)
        assert post(read).status_code==409
        assert not store.get("system","active_card") and snap==initial
        hold=dict(read,card_id="read-keep",symbol="HOLD",weight_pct=0)
        assert post(hold).json()["status"]=="active_no_change"
        assert worker.tick()["status"]=="evaluated"
        assert snap==initial and not store.recent("order_intents")
        packet=c.post("/api/packet",headers=AUTH,json={}).json()
        assert packet["positions"]==[position] and packet["pending_orders"]==[protective]
        evidence=next(x["id"] for x in packet["evidence"] if x["symbol"]=="TQQQ")
        full=dict(schema_version="reason.trade-card.v1",card_id="fixture-full",mode="paper",
                  account_id=packet["account_id"],packet_id=packet["packet_id"],revision=packet["revision"],
                  generated_at=read["generated_at"],activate_before=(now+timedelta(minutes=4)).isoformat(),
                  expires_at=read["expires_at"],sessions=["regular"],assessment="Maintain ten shares.",
                  concentration_reason="One percent fixture",decisions=[dict(symbol="TQQQ",target_weight=.01,
                  entry=dict(kind="immediate"),exits=dict(stop=90,take=115),evidence_ids=[evidence],
                  advantage="Fixture",contrary="Gap",invalidation="Stop",horizon="One session")])
        assert post(dict(full,revision="b"*64)).status_code==409
        assert store.get("system","active_card")["card"]["card_id"]=="read-keep"
        assert post(full).json()["status"]=="active"
        control=store.get("system","control")
        assert post(full).json()["status"]=="duplicate"
        assert store.get("system","control")==control
        assert store.get("system","active_card")["card"]["card_id"]=="fixture-full"
        assert worker.tick()["results"]==[{"symbol":"TQQQ","status":"at-target"}]
        assert snap==initial and not store.recent("order_intents")
