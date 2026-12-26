import time
from fastapi.testclient import TestClient
from reason.cloud import Settings, create_app
from reason.passkeys import ORIGIN
from test_cloud import Store, Broker

HEAD = {"origin":ORIGIN,"X-Reason":"desk"}
GOOGLE = {**HEAD,"authorization":"Bearer fixture"}


class Memory(Store):
    def passkey_transaction(self, mutate):
        state=self.get("system","owner_passkey") or {}
        result=mutate(state)
        self.put("system","owner_passkey",state)
        return result


def client():
    def verify(token):
        return dict(email="owner@example.com",uid="owner",email_verified=True,
                    auth_time=time.time()-(400 if token=="old" else 0),
                    firebase={"sign_in_provider":"google.com"})
    cfg=Settings("test","owner@example.com","test","test","owner","paper-account")
    return TestClient(create_app(cfg,Memory(),verify,Broker()),base_url=ORIGIN)


def test_passkey_origin_fresh_google_rate_and_one_use():
    with client() as c:
        url="/api/passkey/enroll"
        assert c.post(url,json={},headers=HEAD).status_code==401
        assert c.post(url,json={},headers={**GOOGLE,"origin":"https://example.com"}).status_code==403
        assert c.post(url,json={},headers={**GOOGLE,"authorization":"Bearer old"}).status_code==403
        opts=c.post(url,json={},headers=GOOGLE).json()
        assert opts["authenticatorSelection"]["userVerification"]=="required"
        invalid={"challenge":opts["challenge"],"credential":{}}
        assert c.post(url,json=invalid,headers=GOOGLE).status_code==401
        assert "used" in c.post(url,json=invalid,headers=GOOGLE).json()["detail"]
        for _ in range(10):
            assert c.post("/api/passkey/login",json={},headers=HEAD).status_code==200
        assert c.post("/api/passkey/login",json={},headers=HEAD).status_code==429
