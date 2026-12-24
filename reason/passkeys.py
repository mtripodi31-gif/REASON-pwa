"""Single owner, one replaceable discoverable credential, one device session."""
import hashlib
import json
import secrets
import time

from fastapi import Depends, HTTPException, Request, Response
from webauthn import (generate_authentication_options, generate_registration_options,
                      options_to_json, verify_authentication_response, verify_registration_response)
from webauthn.helpers import bytes_to_base64url, base64url_to_bytes
from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, ResidentKeyRequirement,
                                      UserVerificationRequirement)

RP = "reason.directlinemedical.app"
ORIGIN = "https://" + RP
UV = UserVerificationRequirement.REQUIRED
COOKIE = "__session"
LIFE = 7 * 86400


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def same_site(request: Request):
    if request.headers.get("X-Reason") != "desk" or (
        request.method != "GET" and request.headers.get("origin") != ORIGIN
    ):
        raise HTTPException(403, "Use the REASON production site")


def identity(cfg, state):
    return (state.get("email") == cfg.owner_email.lower() and state.get("uid")
            and (not cfg.owner_uid or cfg.owner_uid == state["uid"]))


def session(request, store, cfg, verify):
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Sign in with Google or a passkey")
    same_site(request)
    state = store.get("system", "owner_passkey") or {}
    if not (identity(cfg,state) and state.get("until",0) > time.time()
            and secrets.compare_digest(state.get("session",""), digest(token))):
        raise HTTPException(401, "Passkey session ended. Sign in again.")
    if hasattr(verify,"valid_passkey_owner") and not verify.valid_passkey_owner(state):
        raise HTTPException(401,"Owner access changed. Set up your passkey again with Google.")
    return {"uid":state["uid"], "email":state["email"], "passkey":True}


def install(app, store, cfg, owner):
    def google(claims=Depends(owner)):
        if claims.get("passkey") or not claims.get("uid") or not 0 <= time.time()-claims.get("auth_time",0) < 300:
            raise HTTPException(403, "Sign out and sign in with Google again within five minutes to manage your passkey.")
        return claims

    def begin(kind, claims=None):
        if claims:
            opts = generate_registration_options(
                rp_id=RP, rp_name="REASON", user_name=cfg.owner_email,
                user_id=hashlib.sha256(claims["uid"].encode()).digest(),
                authenticator_selection=AuthenticatorSelectionCriteria(
                    resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UV))
        else:
            opts = generate_authentication_options(rp_id=RP,user_verification=UV)
        data = json.loads(options_to_json(opts))
        now = time.time()
        def issue(state):
            attempts = [t for t in state.get(kind,[]) if t > now-60]
            if len(attempts) >= 10:
                raise HTTPException(429,"Too many attempts. Wait one minute.")
            state[kind] = attempts+[now]
            pending = {k:v for k,v in state.get("pending",{}).items() if v["until"] > now}
            pending[data["challenge"]] = dict(kind=kind,until=now+90,uid=(claims or {}).get("uid"))
            state["pending"] = pending
        store.passkey_transaction(issue)
        return data

    def finish(kind, body, claims=None):
        challenge = body.get("challenge")
        credential = body.get("credential")
        if not isinstance(challenge,str) or not isinstance(credential,dict):
            raise HTTPException(422,"Missing passkey response")
        def consume(state):
            entry = state.get("pending",{}).pop(challenge,None)
            if (not entry or entry["until"] <= time.time() or entry["kind"] != kind
                    or entry["uid"] != (claims or {}).get("uid")):
                raise HTTPException(401,"Expired or used challenge. Try again.")
            return state
        state = store.passkey_transaction(consume)
        try:
            args = dict(credential=credential,expected_challenge=base64url_to_bytes(challenge),
                        expected_rp_id=RP,expected_origin=ORIGIN,require_user_verification=True)
            if claims:
                reg = verify_registration_response(**args)
                def replace(current):
                    current.clear()
                    current.update(uid=claims["uid"], email=cfg.owner_email.lower(), enrolled_at=time.time(),
                        key=bytes_to_base64url(reg.credential_public_key),
                        identifier=bytes_to_base64url(reg.credential_id),count=reg.sign_count)
                store.passkey_transaction(replace)
                return
            if not identity(cfg,state) or credential.get("id") != state["identifier"]:
                raise ValueError()
            auth = verify_authentication_response(**args,
                credential_public_key=base64url_to_bytes(state["key"]),
                credential_current_sign_count=state["count"])
            if bytes_to_base64url(auth.credential_id) != state["identifier"]:
                raise ValueError()
        except Exception:
            raise HTTPException(401,"Passkey verification failed. Try Google recovery.") from None
        token = secrets.token_urlsafe(32)
        def grant(current):
            if current.get("key") != state["key"] or current.get("count") != state["count"]:
                raise HTTPException(401,"Credential changed")
            current.update(count=auth.new_sign_count,session=digest(token),until=time.time()+LIFE)
            current["pending"] = {}
        store.passkey_transaction(grant)
        return token

    @app.post("/api/passkey/enroll", dependencies=[Depends(same_site)])
    def enroll(body:dict, claims=Depends(google)):
        if not body:
            return begin("register",claims)
        finish("register",body,claims)
        return {"ok":True}

    @app.post("/api/passkey/remove", dependencies=[Depends(same_site)])
    def remove(claims=Depends(google)):
        store.passkey_transaction(lambda state:state.clear())
        return {"ok":True}

    @app.post("/api/passkey/login", dependencies=[Depends(same_site)])
    def login(body:dict,response:Response):
        if not body:
            return begin("login")
        token = finish("login",body)
        response.set_cookie(COOKIE,token,max_age=LIFE,secure=True,httponly=True,samesite="strict")
        return {"ok":True}

    @app.post("/api/passkey/logout", dependencies=[Depends(same_site)])
    def logout(request:Request,response:Response):
        token = request.cookies.get(COOKIE)
        def revoke(state):
            if token and state.get("session")==digest(token):
                state.pop("session",None)
        if token:
            store.passkey_transaction(revoke)
        response.delete_cookie(COOKIE,secure=True,httponly=True,samesite="strict")
        return {"ok":True}
