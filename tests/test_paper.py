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
class ActivityBroker(Broker):
    def __init__(self, activities):
        super().__init__();self.activities=activities;self.activity_calls=[]
    def account_activities(self, *, page_token=None, after=None, page_size=100):
        self.activity_calls.append((page_token,after,page_size))
        start=0
        if page_token:
            start=next(i+1 for i,item in enumerate(self.activities) if item['id']==page_token)
        return copy.deepcopy(self.activities[start:start+page_size])


def test_execution_activities_paginate_and_advance_durable_cursor_once_complete():
    activities=[]
    for index in range(101):
        activities.append({'id':f'a-{index:03d}','order_id':'o1','activity_type':'FILL',
            'symbol':'SPY','side':'buy','qty':'1','cum_qty':str(index+1),
            'leaves_qty':str(100-index if index<100 else 0),'price':'100',
            'transaction_time':datetime.now(timezone.utc).isoformat()})
    store,broker=Store(),ActivityBroker(activities)
    broker.submitted=[{'id':'o1','client_order_id':'reason-one','symbol':'SPY','side':'buy',
        'qty':'101','filled_qty':'101','status':'filled'}]
    worker=ExecutionWorker(store,broker,'worker');worker.tick()
    fills=[value for (collection,_),value in store.data.items() if collection=='fills']
    assert len(fills)==101
    assert store.get('system','execution_cursor')['last_activity_id']=='a-100'
    assert broker.activity_calls[0][0] is None and broker.activity_calls[1][0]=='a-099'
    worker.tick()
    assert len([value for (collection,_),value in store.data.items() if collection=='fills'])==101
    assert broker.activity_calls[-1][0]=='a-100'


def test_partial_bracket_is_canceled_then_filled_shares_receive_visible_oco():
    store,broker=Store(),Broker();old_cid=client_order_id('old-card','QQQ','buy','entry')
    partial={'id':'old-order','symbol':'QQQ','client_order_id':old_cid,'status':'partially_filled',
        'qty':'10','filled_qty':'2','order_class':'bracket','legs':[
            {'id':'take','symbol':'QQQ','group_role':'take_profit','type':'limit','limit_price':'115','status':'held'},
            {'id':'stop','symbol':'QQQ','group_role':'stop_loss','type':'stop','stop_price':'90','status':'held'}]}
    broker.orders=[partial];broker.positions=[{'symbol':'QQQ','qty':'2'}]
    store.put('order_intents',old_cid,{'client_order_id':old_cid,'card_id':'old-card','role':'entry','status':'acknowledged','qty':'10'})
    activate(store,card([decision('SPY',.1)],card_id='new-card'))
    worker=ExecutionWorker(store,broker,'worker')
    first=worker.tick()
    assert first['status']=='protection-canceling' and broker.canceled==['old-order']
    assert store.get('system','control')['entries_paused'] is True
    broker.orders=[]
    second=worker.tick()
    assert second['status']=='protection-submitted'
    protective=broker.submitted[-1]
    assert protective['order_class']=='oco' and protective['qty']=='2'
    assert protective['take_profit']['limit_price']=='115.00'
    assert protective['stop_loss']['stop_price']=='90.00'
    broker.orders=[copy.deepcopy(protective)]
    worker.tick()
    migration=store.get('system','protection_migrations')['items'][old_cid]
    assert migration['state']=='complete' and migration['protective_order_id']==protective['id']
    broker.orders=[]
    lost=worker.tick()
    assert lost['status']=='protection-blocked'
    assert store.get('system','protection_migrations')['items'][old_cid]['state']=='protection_lost'


def test_partial_bracket_without_verifiable_exit_prices_fails_closed():
    store,broker=Store(),Broker();cid=client_order_id('old-card','QQQ','buy','entry')
    broker.orders=[{'id':'old-order','symbol':'QQQ','client_order_id':cid,'status':'partially_filled',
        'qty':'10','filled_qty':'2','order_class':'bracket','legs':[]}]
    store.put('order_intents',cid,{'client_order_id':cid,'card_id':'old-card','role':'entry','status':'acknowledged','qty':'10'})
    activate(store,card([decision('SPY',.1)],card_id='new-card'))
    result=ExecutionWorker(store,broker,'worker').tick()
    assert result['status']=='protection-blocked' and not broker.canceled and not broker.submitted
    assert store.get('system','control')['entries_paused'] is True


def test_partial_migration_retries_cancel_after_restart_before_acknowledgement():
    store,broker=Store(),Broker();cid=client_order_id('old-card','QQQ','buy','entry')
    partial={'id':'old-order','symbol':'QQQ','client_order_id':cid,'status':'partially_filled',
        'qty':'10','filled_qty':'2','order_class':'bracket','legs':[
            {'group_role':'take_profit','type':'limit','limit_price':'115'},
            {'group_role':'stop_loss','type':'stop','stop_price':'90'}]}
    broker.orders=[partial];broker.positions=[{'symbol':'QQQ','qty':'2'}]
    store.put('order_intents',cid,{'client_order_id':cid,'card_id':'old-card','role':'entry','qty':'10'})
    store.put('system','protection_migrations',{'items':{cid:{'entry_client_order_id':cid,
        'entry_order_id':'old-order','card_id':'old-card','symbol':'QQQ','qty':2,
        'take':'115','stop':'90','state':'cancel_requested'}}})
    worker=ExecutionWorker(store,broker,'restarted')
    result=worker.tick()
    assert result['status']=='protection-canceling' and broker.canceled==['old-order']


def test_restart_discovers_terminal_partial_and_submits_recovery_oco():
    store,broker=Store(),Broker();cid=client_order_id('old-card','QQQ','buy','entry')
    terminal={'id':'old-order','symbol':'QQQ','client_order_id':cid,'status':'canceled',
        'qty':'10','filled_qty':'2','order_class':'bracket','legs':[
            {'group_role':'take_profit','type':'limit','limit_price':'115','status':'canceled'},
            {'group_role':'stop_loss','type':'stop','stop_price':'90','status':'canceled'}]}
    broker.submitted=[terminal];broker.positions=[{'symbol':'QQQ','qty':'2'}]
    store.put('order_intents',cid,{'client_order_id':cid,'card_id':'old-card','role':'entry','qty':'10'})
    result=ExecutionWorker(store,broker,'restarted').tick()
    assert result['status']=='protection-submitted'
    assert broker.submitted[-1]['order_class']=='oco' and broker.submitted[-1]['qty']=='2'
    assert not broker.canceled


def test_done_for_day_is_not_treated_as_terminal_remainder():
    store,broker=FencedStore(),Broker();cid='reason-day-order';store.reservations[cid]=50
    store.put('order_intents',cid,{'client_order_id':cid,'role':'entry','qty':'10','status':'acknowledged'})
    broker.submitted=[{'id':'o1','client_order_id':cid,'symbol':'SPY','side':'buy','qty':'10',
        'filled_qty':'2','status':'done_for_day'}]
    ExecutionWorker(store,broker,'worker').tick()
    assert cid in store.reservations
    assert store.get('order_intents',cid)['terminal_partial'] is False


@pytest.mark.parametrize("filled,expected",[("4","protection-submitted"),("10","protection-blocked")])
def test_fill_during_cancellation(filled,expected):
    store,broker=Store(),Broker()
    cid=client_order_id("old","QQQ","buy","entry")
    store.put("order_intents",cid,{"role":"entry","status":"acknowledged","qty":"10"})
    store.put("system","protection_migrations",{"items":{cid:dict(state="cancel_requested",
        symbol="QQQ",qty=2,take="115",stop="90",entry_order_id="parent")}})
    broker.submitted=[dict(id="parent",symbol="QQQ",client_order_id=cid,qty="10",filled_qty=filled,
                           status="filled" if filled=="10" else "canceled",side="buy")]
    broker.positions=[dict(symbol="QQQ",qty=filled)]
    assert ExecutionWorker(store,broker).tick()["status"]==expected
    if filled=="4":
        assert broker.submitted[-1]["qty"]=="4"
    else:
        assert len(broker.submitted)==1


@pytest.mark.parametrize("hold", [False, True], ids=["idle", "hold"])
def test_snapshot_advances_without_orders(monkeypatch, hold):
    monkeypatch.setenv("REASON_MOMENTUM", "0")
    store, broker = Store(), Broker()
    if hold:
        activate(store, card([]))
    worker = ExecutionWorker(store, broker, "worker")
    start = datetime.now(timezone.utc)
    for seconds, shares in [(0, "8"), (10, "7")]:
        observed = (start + timedelta(seconds=seconds)).isoformat()
        monkeypatch.setattr("reason.paper.stamp", lambda: observed)
        broker.positions = [{"symbol": "TQQQ", "qty": shares}]
        result = worker.tick()
        assert result["status"] == ("evaluated" if hold else "idle")
        saved = store.get("system", "paper_snapshot")
        assert saved["at"] == observed
        assert saved["positions"] == broker.positions
        assert saved["account"]["id"] == "paper"
        assert saved["orders"] == []
        assert not broker.submitted and not broker.canceled
        assert not any(collection == "order_intents" for collection, _ in store.data)
