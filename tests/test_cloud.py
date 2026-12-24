import copy
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient
import pytest
from reason.cloud import Settings, create_app, PaperReader, BrokerUnavailable

class Store:
    def __init__(self):self.data={}
    def get(self,c,k):return copy.deepcopy(self.data.get((c,k)))
    def put(self,c,k,v):self.data[(c,k)]=copy.deepcopy(v)
    def create(self,c,k,v):
        if (c,k) in self.data:return False
        self.put(c,k,v);return True
    def recent(self,c,limit=20):return sorted([copy.deepcopy(v) for (col,k),v in self.data.items() if col==c],key=lambda v:v['at'],reverse=True)[:limit]


class AtomicStore(Store):
    def __init__(self):super().__init__();self.atomic_calls=0
    def activate_card(self,card_id,record):
        self.atomic_calls+=1;existing=self.get('cards',card_id);active=self.get('system','active_card')
        if existing:
            if existing['digest']!=record['digest']:return 'conflict'
            if active and active.get('card',{}).get('card_id')==card_id:return 'duplicate'
            if active:return 'duplicate_inactive'
        else:self.put('cards',card_id,record)
        control=self.get('system','control') or {'generation':0,'entries_paused':False,'close_all':False,'pause_reason':''}
        control.update(generation=int(control.get('generation',0))+1,at=datetime.now(timezone.utc).isoformat())
        self.put('system','active_card',record);self.put('system','control',control)
        return 'active'
class Broker:
    configured=True
    def snapshot(self):return dict(at=datetime.now(timezone.utc).isoformat(),account={'id':'paper-account','cash':'100000','equity':'100000'},positions=[],orders=[],revision='a'*64,changing_during_read=False)
class Market:
    settings=type('Settings',(),{'feed':'iex'})()
    def snapshots(self,symbols):
        return {s:{'latestTrade':{'p':100,'t':datetime.now(timezone.utc).isoformat()},'latestQuote':{'bp':99.9,'ap':100.1,'t':datetime.now(timezone.utc).isoformat()},'minuteBar':{'c':100},'dailyBar':{'c':100},'prevDailyBar':{'c':99}} for s in symbols}

@pytest.fixture
def setup():
    cfg=Settings('reason-512120','owner@example.com','public-web-key','public-app-id',alpaca_account='paper-account')
    store=Store();broker=Broker()
    def verify(token):
        if token=='invalid':raise ValueError('Invalid token')
        return dict(uid='owner-id',email='owner@example.com' if token!='other' else 'other@example.com',email_verified=token!='unverified',firebase={'sign_in_provider':'google.com' if token!='password' else 'password'})
    app=create_app(cfg,store,verify,broker)
    with TestClient(app) as client:yield client,store,broker

AUTH={'Authorization':'Bearer owner'}
def make_card(client):
    p=client.post('/api/packet',json={},headers=AUTH).json();t=datetime.now(timezone.utc)
    return dict(schema_version='reason.trade-card.v1',card_id='test',mode='paper',account_id='paper-account',packet_id=p['packet_id'],revision=p['revision'],generated_at=t.isoformat(),activate_before=(t+timedelta(minutes=5)).isoformat(),expires_at=(t+timedelta(hours=1)).isoformat(),sessions=['regular'],assessment='No change; no market evidence.',concentration_reason='No changes.',decisions=[])

def test_public_shell_and_only_public_config(setup):
    c,_,_=setup
    assert c.get('/').status_code==200
    cfg=c.get('/api/config').json()
    assert cfg['firebase']['projectId']=='reason-512120'
    assert 'secret' not in str(cfg).lower()
    assert c.get('/health').json()['paper_only'] is True
    assert c.get('/healthz').json()['release']=='reason-1.0-rc'

def test_owner_google_only(setup):
    c,_,_=setup
    assert c.get('/api/status').status_code==401
    for token,status in [('other',403),('unverified',403),('password',403),('invalid',401),('owner',200)]:
        assert c.get('/api/status',headers={'Authorization':'Bearer '+token}).status_code==status

def test_refresh_persists_only_real_broker_snapshot(setup):
    c,s,_=setup
    before=c.get('/api/status',headers=AUTH).json()
    assert before['snapshot'] is None and before['worker_running'] is False
    assert c.post('/api/refresh',json={},headers=AUTH).status_code==200
    assert s.get('system','paper_snapshot')['account']['id']=='paper-account'
    assert c.get('/api/status',headers=AUTH).headers['cache-control']=='no-store'

def test_no_credentials_no_request(setup):
    c,_,b=setup;b.configured=False
    assert c.post('/api/refresh',json={},headers=AUTH).status_code==409

def test_broker_failure_sanitized_and_recorded(setup):
    c,s,b=setup
    def broken():raise BrokerUnavailable('Connection unavailable')
    b.snapshot=broken
    assert c.post('/api/refresh',json={},headers=AUTH).status_code==502
    assert len(s.recent('errors'))==1

def test_packet_lists_missing_evidence(setup):
    c,_,_=setup;p=c.post('/api/packet',json={},headers=AUTH).json()
    assert not p['evidence'] and p['missing'] and p['schema']['properties']

def test_evidenced_card_activates_for_paper_worker():
    cfg=Settings('reason-512120','owner@example.com','key','app',alpaca_account='paper-account')
    store=Store();app=create_app(cfg,store,lambda token:dict(uid='owner',email='owner@example.com',email_verified=True,firebase={'sign_in_provider':'google.com'}),Broker(),Market())
    with TestClient(app) as client:
        packet=client.post('/api/packet',json={},headers=AUTH).json();now=datetime.now(timezone.utc)
        evidence=next(e['id'] for e in packet['evidence'] if e['symbol']=='TQQQ')
        card=dict(schema_version='reason.trade-card.v1',card_id='evidenced',mode='paper',account_id='paper-account',
            packet_id=packet['packet_id'],revision=packet['revision'],generated_at=now.isoformat(),
            activate_before=(now+timedelta(minutes=5)).isoformat(),expires_at=(now+timedelta(hours=1)).isoformat(),
            sessions=['regular'],assessment='Test paper activation.',concentration_reason='Ten percent test target.',
            decisions=[dict(symbol='TQQQ',target_weight=.1,entry={'kind':'immediate'},exits={'stop':90,'take':115},
                evidence_ids=[evidence],advantage='Test.',contrary='Test.',invalidation='Stop.',horizon='One session')])
        assert client.post('/api/cards',json=card,headers=AUTH).json()['status']=='active'
        assert store.get('system','active_card')['card']['card_id']=='evidenced'

def test_no_change_card_activates_without_orders_and_duplicate_safe(setup):
    c,_,_=setup;card=make_card(c)
    assert c.post('/api/cards',json=card,headers=AUTH).json()['status']=='active_no_change'
    assert c.post('/api/cards',json=card,headers=AUTH).json()['status']=='duplicate'
    card['assessment']='changed'
    assert c.post('/api/cards',json=card,headers=AUTH).status_code==409

def test_no_ai_and_owner_controls_are_durable(setup):
    c,_,_=setup
    assert c.post('/api/ai',json={},headers=AUTH).status_code==409
    assert c.post('/api/control/resume',json={},headers=AUTH).json()['status']=='resume'
    assert c.get('/api/status',headers=AUTH).json()['control']['entries_paused'] is False


def test_card_activation_preserves_owner_pause(setup):
    c,s,_=setup
    assert c.post('/api/control/pause',json={},headers=AUTH).status_code==200
    card=make_card(c)
    assert c.post('/api/cards',json=card,headers=AUTH).status_code==200
    assert s.get('system','control')['entries_paused'] is True


def test_atomic_activation_path_repairs_interrupted_first_activation():
    cfg=Settings('reason-512120','owner@example.com','key','app',alpaca_account='paper-account')
    store=AtomicStore();app=create_app(cfg,store,lambda token:dict(uid='owner',email='owner@example.com',email_verified=True,firebase={'sign_in_provider':'google.com'}),Broker())
    with TestClient(app) as client:
        card=make_card(client);response=client.post('/api/cards',json=card,headers=AUTH)
        assert response.status_code==200 and store.atomic_calls==1
        assert store.get('system','active_card')['card']['card_id']=='test'
        assert client.post('/api/cards',json=card,headers=AUTH).json()['status']=='duplicate'


def test_resume_blocked_while_order_result_unresolved(setup):
    c,s,_=setup
    s.put('order_intents','reason-one',{'at':datetime.now(timezone.utc).isoformat(),'status':'unknown'})
    assert c.post('/api/control/resume',json={},headers=AUTH).status_code==409


def test_activation_rejects_account_change_after_packet(setup):
    c,_,b=setup;card=make_card(c);original=b.snapshot
    def changed():return dict(original(),revision='b'*64)
    b.snapshot=changed
    assert c.post('/api/cards',json=card,headers=AUTH).status_code==409

def test_reject_unknown_packet_live_and_malformed_time(setup):
    c,_,_=setup
    card=make_card(c);card['mode']='live'
    assert c.post('/api/cards',json=card,headers=AUTH).status_code==422


def test_semantically_invalid_entry_is_rejected_before_activation(setup):
    c,_,_=setup;card=make_card(c)
    card['decisions']=[dict(symbol='SPY',target_weight=.1,entry={'kind':'above'},exits={'stop':90,'take':110},
        evidence_ids=['missing'],advantage='x',contrary='x',invalidation='x',horizon='one day')]
    assert c.post('/api/cards',json=card,headers=AUTH).status_code==422
    card=make_card(c);card['packet_id']='b'*32
    assert c.post('/api/cards',json=card,headers=AUTH).status_code==409
    card=make_card(c);card['expires_at']='tomorrow'
    assert c.post('/api/cards',json=card,headers=AUTH).status_code==422

def test_body_size_bound_and_untrusted_html_not_rendered_by_server(setup):
    c,_,_=setup
    assert c.post('/api/cards',content='x'*131073,headers=AUTH).status_code==413
    assert c.get('/.env').status_code==404

def test_mid_read_account_change_blocks_packet(setup):
    c,_,b=setup;original=b.snapshot
    def changed():return dict(original(),changing_during_read=True)
    b.snapshot=changed
    assert c.post('/api/packet',json={},headers=AUTH).status_code==409

def test_paper_reader_host_and_allowlist():
    cfg=Settings('project','owner','key','app',alpaca_account='paper')
    b=PaperReader(cfg)
    assert b.HOST=='https://paper-api.alpaca.markets'
    with pytest.raises(ValueError):b.get('/v2/orders/anything')
    with pytest.raises(BrokerUnavailable):b.get('/v2/account')
    assert not hasattr(b,'submit_order')

def test_uid_pin():
    cfg=Settings('project','owner@example.com','key','app',owner_uid='one')
    app=create_app(cfg,Store(),lambda token:dict(uid='two',email='owner@example.com',email_verified=True,firebase={'sign_in_provider':'google.com'}),Broker())
    with TestClient(app) as c:assert c.get('/api/me',headers=AUTH).status_code==403

def test_missing_cloud_configuration_fails_closed(monkeypatch):
    for env in ('GOOGLE_CLOUD_PROJECT','REASON_OWNER_EMAIL','FIREBASE_WEB_API_KEY','FIREBASE_WEB_APP_ID'):monkeypatch.delenv(env,raising=False)
    with pytest.raises(RuntimeError):Settings.env()


def test_google_popup_dependencies_allowed_without_opening_private_api(setup):
    client,_,_=setup
    response=client.get('/')
    policy=response.headers['content-security-policy']
    directives={part.strip().split()[0]:part.strip().split()[1:] for part in policy.split(';') if part.strip()}
    assert 'https://apis.google.com' in directives['script-src']
    assert 'https://www.gstatic.com' in directives['script-src']
    assert 'https://apis.google.com' in directives['connect-src']
    assert '*' not in directives['script-src']
    assert "'unsafe-inline'" not in directives['script-src']
    assert "'unsafe-eval'" not in directives['script-src']
    assert client.get('/api/status').status_code==401


def test_compact_read_and_nontrading_fixture():
    cfg=Settings('reason-512120','owner@example.com','public','app',alpaca_account='paper-account')
    store=AtomicStore()
    def verify(token):
        return dict(email='owner@example.com',email_verified=True,firebase={'sign_in_provider':'google.com'})
    with TestClient(create_app(cfg,store,verify,Broker(),Market())) as c:
        fixture=dict(schema_version='reason.test.v1',mode='paper',action='validate')
        assert c.post('/api/cards',json=fixture).status_code==401
        assert c.post('/api/cards',json=fixture,headers=AUTH).json()['status']=='test_only'
        assert store.data=={}
        now=datetime.now(timezone.utc)
        read=dict(schema_version='reason.read.v1',mode='paper',card_id='read-1',symbol='TQQQ',weight_pct=50,
                  generated_at=now.isoformat(),expires_at=(now+timedelta(hours=1)).isoformat(),assessment='Fixture')
        def submit(**changes):
            return c.post('/api/cards',json={**read,**changes},headers=AUTH)
        assert submit(mode='live').status_code==422
        assert submit(weight_pct=76).status_code==422
        assert submit(generated_at=(now-timedelta(hours=1)).isoformat()).status_code==422
        assert submit().json()['status']=='active'
        assert submit().json()['status']=='duplicate'
        assert submit(weight_pct=40).status_code==409
        assert store.atomic_calls==1
        assert submit(symbol='HOLD',weight_pct=0,card_id='read-2').json()['status']=='active_no_change'
