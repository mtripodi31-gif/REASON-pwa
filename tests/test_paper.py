import copy
from datetime import datetime, timedelta, timezone
import pytest

from reason.paper import ExecutionWorker, WorkerSettings, client_order_id, latest_price, market_evidence, PaperError


class Store:
    def __init__(self): self.data={}
    def get(self,c,k): return copy.deepcopy(self.data.get((c,k)))
    def put(self,c,k,v): self.data[(c,k)]=copy.deepcopy(v)
    def create(self,c,k,v):
        if (c,k) in self.data: return False
        self.put(c,k,v); return True


class FencedStore(Store):
    def __init__(self):
        super().__init__();self.generation=3;self.lease_valid=True;self.reservations={}
    def claim_lease(self,owner,ttl):
        return {'owner':owner,'generation':self.generation} if self.lease_valid else None
    def renew_lease(self,owner,generation,ttl):
        return self.lease_valid and generation==self.generation
    def reserve_cash(self,owner,generation,intent_id,amount,available_cash):
        if not self.renew_lease(owner,generation,45):return False
        if intent_id in self.reservations:return True
        if sum(self.reservations.values())+amount>available_cash+1e-8:return False
        self.reservations[intent_id]=amount;return True
    def release_cash_reservation(self,intent_id):
        return self.reservations.pop(intent_id,None) is not None


class Broker:
    def __init__(self):
        self.settings=WorkerSettings('project','paper','key','secret','iex',True)
        self.submitted=[];self.canceled=[]
        self.positions=[];self.orders=[]
    def snapshot(self):
        return ({'id':'paper','equity':'100000','cash':'100000'},copy.deepcopy(self.positions),copy.deepcopy(self.orders))
    def snapshots(self,symbols):
        observed=datetime.now(timezone.utc).isoformat()
        return {s:{'latestTrade':{'p':100,'t':observed},'latestQuote':{'bp':99.9,'ap':100.1,'t':observed},'minuteBar':{'c':100,'t':observed},'dailyBar':{'c':100},'prevDailyBar':{'c':98}} for s in symbols}
    def by_client_id(self,cid): return next((o for o in self.submitted if o['client_order_id']==cid),None)
    def submit(self,payload):
        order=dict(payload,id='order-'+str(len(self.submitted)+1),status='accepted')
        self.submitted.append(order);return order
    def cancel(self,oid): self.canceled.append(oid)
    def recent_orders(self): return copy.deepcopy(self.submitted)


def card(decisions,expires=None,card_id='card-1'):
    now=datetime.now(timezone.utc)
    return {'card_id':card_id,'expires_at':(expires or now+timedelta(hours=1)).isoformat(),'decisions':decisions}


def decision(symbol='TQQQ',weight=.1):
    return {'symbol':symbol,'target_weight':weight,'entry':{'kind':'immediate','price':None},
            'exits':{'stop':90,'take':115},'evidence_ids':['evidence'],
            'advantage':'test','contrary':'test','invalidation':'test','horizon':'test'}


def activate(store,value):
    store.put('system','active_card',{'card':value,'status':'active','revision':'a'*64})
    store.put('system','control',{'entries_paused':False,'close_all':False,'generation':1})


def test_market_evidence_has_stable_ids_and_feed_label():
    evidence=market_evidence(Broker(),['TQQQ'])
    assert evidence[0]['id'].startswith('alpaca:iex:TQQQ:')
    assert evidence[0]['feed']=='iex' and evidence[0]['latest_quote']['ap']==100.1


def test_worker_submits_cash_only_bracket_with_deterministic_id():
    store,broker=Store(),Broker();activate(store,card([decision()]))
    result=ExecutionWorker(store,broker,'worker').tick()
    assert result['status']=='evaluated' and len(broker.submitted)==1
    order=broker.submitted[0]
    assert order['order_class']=='bracket' and order['side']=='buy' and order['qty']=='100'
    assert order['client_order_id']==client_order_id('card-1','TQQQ','buy','entry')
    ExecutionWorker(store,broker,'worker').tick()
    assert len(broker.submitted)==1


def test_pre_submit_cash_recheck_blocks_aggregate_limit_buffer_overcommit():
    store,broker=Store(),Broker();activate(store,card([decision('SPY',.6),decision('QQQ',.4)]))
    result=ExecutionWorker(store,broker,'worker').tick()
    assert len(broker.submitted)==1
    assert any(item.get('reason')=='insufficient unreserved broker cash' for item in result['results'])


def test_lease_generation_is_rechecked_before_broker_write():
    store,broker=FencedStore(),Broker();activate(store,card([decision()]))
    original=store.reserve_cash
    def lose_after_reserve(*args):
        result=original(*args);store.lease_valid=False;return result
    store.reserve_cash=lose_after_reserve
    result=ExecutionWorker(store,broker,'worker').tick()
    # Reservation is fenced first; loss before the external submit must stop the tick.
    assert result['status']=='error' and not broker.submitted


def test_restart_after_lost_lease_marks_unacknowledged_intent_unknown_without_retry():
    store,broker=FencedStore(),Broker();activate(store,card([decision()]))
    original=store.reserve_cash
    def lose_after_reserve(*args):
        result=original(*args);store.lease_valid=False;return result
    store.reserve_cash=lose_after_reserve
    ExecutionWorker(store,broker,'first').tick()
    store.reserve_cash=original;store.lease_valid=True;store.generation=4
    result=ExecutionWorker(store,broker,'second').tick()
    cid=client_order_id('card-1','TQQQ','buy','entry')
    assert result['status']=='evaluated' and not broker.submitted
    assert store.get('order_intents',cid)['status']=='unknown'
    assert store.get('system','control')['entries_paused'] is True


def test_cash_reservation_is_durable_until_order_is_broker_visible():
    store,broker=FencedStore(),Broker();activate(store,card([decision()]))
    worker=ExecutionWorker(store,broker,'worker');worker.tick()
    cid=broker.submitted[0]['client_order_id']
    assert cid in store.reservations
    assert store.get('order_intents',cid)['lease_generation']==3
    broker.orders=[copy.deepcopy(broker.submitted[0])]
    worker.tick()
    assert cid not in store.reservations


def test_pause_blocks_new_entry_but_allows_short_close():
    store,broker=Store(),Broker();broker.positions=[{'symbol':'QQQ','qty':'-5'}]
    activate(store,card([decision('QQQ',0)]));store.put('system','control',{'entries_paused':True,'close_all':False,'generation':1})
    ExecutionWorker(store,broker,'worker').tick()
    assert broker.submitted[0]['side']=='buy' and broker.submitted[0]['position_intent']=='buy_to_close'


def test_expiry_cancels_only_reason_orders():
    store,broker=Store(),Broker();broker.orders=[
        {'id':'one','symbol':'TQQQ','client_order_id':'reason-owned','status':'accepted'},
        {'id':'two','symbol':'SPY','client_order_id':'manual','status':'accepted'}]
    activate(store,card([decision()],datetime.now(timezone.utc)-timedelta(seconds=1)))
    result=ExecutionWorker(store,broker,'worker').tick()
    assert result['status']=='expired' and broker.canceled==['one']


def test_protective_order_does_not_masquerade_as_working_entry():
    store,broker=Store(),Broker();broker.positions=[{'symbol':'SPY','qty':'10'}]
    broker.orders=[{'id':'exit','symbol':'SPY','client_order_id':'reason-exit','status':'accepted','order_class':'oco'}]
    activate(store,card([decision('SPY',.2)]))
    result=ExecutionWorker(store,broker,'worker').tick()
    assert any(item['status']=='submitted' for item in result['results'])
    assert len(broker.submitted)==1


def test_replacement_card_waits_for_obsolete_entry_cancellation():
    store,broker=Store(),Broker();old_cid=client_order_id('old-card','QQQ','buy','entry')
    broker.orders=[{'id':'old-order','symbol':'QQQ','client_order_id':old_cid,'status':'accepted','order_class':'bracket'}]
    store.put('order_intents',old_cid,{'client_order_id':old_cid,'card_id':'old-card','role':'entry','status':'acknowledged'})
    activate(store,card([decision('SPY',.1)],card_id='new-card'))
    worker=ExecutionWorker(store,broker,'worker');first=worker.tick()
    assert first['status']=='replacement-canceling' and broker.canceled==['old-order'] and not broker.submitted
    broker.orders=[];second=worker.tick()
    assert second['status']=='evaluated' and broker.submitted[0]['symbol']=='SPY'


def test_replacement_never_cancels_partially_filled_entry_or_its_protection():
    store,broker=Store(),Broker();old_cid=client_order_id('old-card','QQQ','buy','entry')
    broker.orders=[{'id':'old-order','symbol':'QQQ','client_order_id':old_cid,'status':'partially_filled','filled_qty':'2','order_class':'bracket'}]
    store.put('order_intents',old_cid,{'client_order_id':old_cid,'card_id':'old-card','role':'entry','status':'acknowledged'})
    activate(store,card([decision('SPY',.1)],card_id='new-card'))
    result=ExecutionWorker(store,broker,'worker').tick()
    assert result['status']=='replacement-blocked' and not broker.canceled and not broker.submitted
    assert store.get('system','control')['entries_paused'] is True


def test_close_all_never_cancels_external_order_and_closes_both_sides():
    store,broker=Store(),Broker();broker.positions=[{'symbol':'SPY','qty':'3'},{'symbol':'QQQ','qty':'-2'}]
    broker.orders=[{'id':'one','symbol':'SPY','client_order_id':'reason-owned','status':'accepted'},
                   {'id':'two','symbol':'QQQ','client_order_id':'manual','status':'accepted'}]
    store.put('system','control',{'entries_paused':True,'close_all':True,'generation':7})
    ExecutionWorker(store,broker,'worker').tick()
    assert broker.canceled==['one']
    assert {(o['symbol'],o['side']) for o in broker.submitted}=={('SPY','sell'),('QQQ','buy')}
    assert store.get('system','control')['close_all'] is True


def test_stale_or_crossed_execution_reference_fails_closed():
    old=(datetime.now(timezone.utc)-timedelta(minutes=10)).isoformat()
    item={'symbol':'SPY','latestTrade':{},'latest_trade':{'p':100,'t':old},'latest_quote':{'bp':101,'ap':100,'t':old},'minute_bar':{}}
    with pytest.raises(PaperError):latest_price(item,120)


def test_idle_tick_still_refreshes_snapshot():
    store,broker=Store(),Broker()
    result=ExecutionWorker(store,broker,'worker').tick()
    assert result['status']=='idle' and store.get('system','paper_snapshot')['pre_submission'] is True


def test_partial_fill_is_recorded_idempotently_then_final_fill_is_distinct():
    store,broker=Store(),Broker();order={'id':'o1','client_order_id':'reason-one','symbol':'SPY','side':'buy','filled_qty':'2','filled_avg_price':'100','status':'partially_filled'}
    broker.submitted=[order]
    worker=ExecutionWorker(store,broker,'worker');worker.tick();worker.tick()
    fills=[v for (c,k),v in store.data.items() if c=='fills']
    assert len(fills)==1 and fills[0]['partial'] is True
    order.update(status='filled',filled_qty='3',filled_avg_price='101')
    worker.tick();fills=[v for (c,k),v in store.data.items() if c=='fills']
    assert len(fills)==2 and any(not f['partial'] for f in fills)


def test_math_precedence_expiry_and_restart(monkeypatch):
    from reason import momentum
    monkeypatch.setenv("REASON_MOMENTUM","1")
    store,broker=Store(),Broker()
    broker.asset=lambda s: {"status":"active","tradable":True,"class":"us_equity"}
    broker.clock=lambda: {"is_open":True}
    monkeypatch.setattr(momentum,"signal",lambda b,n:(n.astimezone(momentum.ZoneInfo("America/New_York")).date().isoformat(),"UPRO",{}))
    worker=ExecutionWorker(store,broker)
    activate(store,card([]))
    assert worker.tick()["status"]=="evaluated" and not broker.submitted
    activate(store,card([],datetime.now(timezone.utc)-timedelta(seconds=1)))
    assert worker.tick()["status"]=="expired"
    broker.clock=lambda: {"is_open":False}
    assert worker.tick()["status"]=="idle"
    broker.clock=lambda: {"is_open":True}
    assert worker.tick()["status"]=="math-submitted"
    assert broker.submitted[0]["time_in_force"]=="gtc"
    assert ExecutionWorker(store,broker).tick()["status"]=="already-attempted"
    broker.positions=[{"symbol":"UPRO","qty":"3"}]
    assert worker.tick()["status"]=="hold"
    assert len(broker.submitted)==1


def test_signal_both_directions_and_cash():
    from reason.momentum import PAIRS, select
    series={s:[100]*21 for s in PAIRS}
    assert select(series) is None
    series["QQQ"][-1]=103
    assert select(series)=="TQQQ"
    series["DIA"][-1]=95
    assert select(series)=="SDOW"
    series["SPY"].pop()
    with pytest.raises(ValueError):
        select(series)


def test_disconnect_after_post_freezes_entries():
    store,broker=Store(),Broker()
    activate(store,card([decision()]))
    def offline(order):
        raise TimeoutError("network lost")
    broker.submit=offline
    ExecutionWorker(store,broker).tick()
    assert store.get("system","control")["entries_paused"]
