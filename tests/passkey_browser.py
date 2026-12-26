"""Offline browser to FastAPI WebAuthn round trip with a simulated platform authenticator."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from test_passkeys import client, GOOGLE, HEAD, ORIGIN


with client() as api, sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"),
        args=["--disable-background-networking","--host-resolver-rules=MAP * ~NOTFOUND"])
    page=browser.new_page(service_workers="block")
    page.set_default_timeout(4000)
    dev=page.context.new_cdp_session(page)
    dev.send("WebAuthn.enable")
    dev.send("WebAuthn.addVirtualAuthenticator",{"options":{
        "protocol":"ctap2","transport":"internal","hasResidentKey":True,
        "hasUserVerification":True,"isUserVerified":True,"automaticPresenceSimulation":True}})
    def route(r):
        req=r.request
        url=urlsplit(req.url)
        if url.netloc=="www.gstatic.com" and url.path.endswith("/firebase-app.js"):
            return r.fulfill(content_type="text/javascript",body="export function initializeApp(){}")
        if url.netloc=="www.gstatic.com" and url.path.endswith("/firebase-auth.js"):
            return r.fulfill(content_type="text/javascript",body="""
              let listener;
              export function getAuth(){return {}}
              export function setPersistence(){}
              export function signOut(){listener(null)}
              export class GoogleAuthProvider{}
              export function onAuthStateChanged(auth,fn){listener=fn;fn(null)}
              export function signInWithPopup(){listener({getIdToken:async()=>'fixture'})}
            """)
        if not req.url.startswith(ORIGIN+"/"):
            return r.abort()
        api.cookies.clear()
        response=api.request(req.method,req.url,headers=req.all_headers(),content=req.post_data_buffer)
        r.fulfill(status=response.status_code,headers=dict(response.headers),body=response.content)
    page.context.route("**/*",route)
    assert api.get("/api/status").status_code==401
    assert api.post("/api/passkey/login",headers={**HEAD,"origin":"https://other.test"},json={}).status_code==403
    options=api.post("/api/passkey/login",headers=HEAD,json={}).json()
    assert options["rpId"]==urlsplit(ORIGIN).hostname
    page.on("dialog",lambda d:d.accept())
    page.on("pageerror",lambda e:print(e))
    page.goto(ORIGIN)
    page.locator("#signin").click()
    page.locator("summary").click()
    page.locator("#enroll").click()
    page.get_by_text("Passkey ready.",exact=False).wait_for()
    page.locator("#signout").click()
    page.locator("#signin").wait_for()
    page.locator("#device-login").click()
    page.get_by_text("owner@example.com · Passkey").wait_for()
    page.reload()
    page.get_by_text("owner@example.com · Passkey").wait_for()
    cookie=next(c for c in page.context.cookies() if c['name']=='__session')
    assert cookie['secure'] and cookie['httpOnly'] and cookie['sameSite']=='Strict'
    old={**HEAD,"cookie":"__session="+cookie["value"]}
    assert api.post("/api/passkey/remove",headers=old,json={}).status_code==403
    page.locator("#signout").click()
    page.locator("#signin").wait_for()
    assert api.get("/api/me",headers=old).status_code==401
    page.locator("#device-login").click()
    page.get_by_text("owner@example.com · Passkey").wait_for()
    assert api.post("/api/passkey/remove",headers=GOOGLE,json={}).status_code==200
    page.reload()
    page.locator("#signin").wait_for()
    browser.close()
    print("Passkey enrollment, login, persistence, logout and Google revocation passed")
