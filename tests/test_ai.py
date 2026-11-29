from reason.ai import AIGateway, AIProfile, estimate_upper_bound


class Store:
    def __init__(self):self.data={}
    def get(self,c,k):return self.data.get((c,k))
    def put(self,c,k,v):self.data[(c,k)]=v.copy()
    def create(self,c,k,v):
        if (c,k) in self.data:return False
        self.put(c,k,v);return True


class Provider:
    def __init__(self,error=None):self.calls=0;self.error=error
    def generate(self,**kwargs):
        self.calls+=1
        if self.error:raise self.error
        return {'card':{'schema_version':'reason.trade-card.v1'},'usage':{'input_tokens':100,'output_tokens':20}}


PROFILE=AIProfile('standard','configured-model',1000,200,2,10)
PACKET={'packet_id':'a'*32,'revision':'b'*64,'schema':{}}


def test_disabled_gateway_never_calls_provider():
    provider=Provider();gateway=AIGateway(Store(),provider,{'standard':PROFILE})
    try:gateway.run(idempotency_key='one',packet=PACKET,profile_name='standard',prompt_version='v1',input_tokens=100)
    except RuntimeError:pass
    assert provider.calls==0


def test_explicit_request_is_idempotent_and_cost_bounded():
    store,provider=Store(),Provider();gateway=AIGateway(store,provider,{'standard':PROFILE},enabled=True,monthly_limit_usd=1)
    first=gateway.run(idempotency_key='one',packet=PACKET,profile_name='standard',prompt_version='v1',input_tokens=100)
    second=gateway.run(idempotency_key='one',packet=PACKET,profile_name='standard',prompt_version='v1',input_tokens=100)
    assert first['state']=='complete' and second==first and provider.calls==1
    assert estimate_upper_bound(PROFILE,100)==.0022


def test_timeout_is_charge_uncertain_and_never_retried():
    store,provider=Store(),Provider(TimeoutError());gateway=AIGateway(store,provider,{'standard':PROFILE},enabled=True,monthly_limit_usd=1)
    result=gateway.run(idempotency_key='one',packet=PACKET,profile_name='standard',prompt_version='v1',input_tokens=100)
    assert result['state']=='charge_uncertain' and result['provider_attempts']==1
    gateway.run(idempotency_key='one',packet=PACKET,profile_name='standard',prompt_version='v1',input_tokens=100)
    assert provider.calls==1


def test_spending_limit_blocks_before_call():
    provider=Provider();gateway=AIGateway(Store(),provider,{'standard':PROFILE},enabled=True,monthly_limit_usd=.001)
    try:gateway.run(idempotency_key='one',packet=PACKET,profile_name='standard',prompt_version='v1',input_tokens=100)
    except RuntimeError:pass
    assert provider.calls==0
