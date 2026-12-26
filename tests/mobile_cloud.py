"""Offline browser fixture. Run with Playwright and Chromium installed."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import json
import os

ROOT = Path(__file__).resolve().parents[1]
fixture = {"schema_version":"reason.test.v1","mode":"paper","action":"validate"}


def route(r):
    path = r.request.url.split("/",3)[-1]
    if path.endswith("firebase-app.js"):
        return r.fulfill(content_type="text/javascript",body="export function initializeApp(){}")
    if path.endswith("firebase-auth.js"):
        return r.fulfill(content_type="text/javascript",body="""
          let listener;
          export function getAuth(){return {}}
          export function setPersistence(){}
          export class GoogleAuthProvider{}
          export function onAuthStateChanged(auth,fn){listener=fn;if(!window.stallAuth)fn(null)}
          export function signInWithPopup(){listener({getIdToken:async()=>'fixture'})}
        """)
    if path=="api/config":
        return r.fulfill(json={"firebase":{}})
    if path=="api/me" and "authorization" not in r.request.headers:
        return r.fulfill(status=401,json={})
    if path.startswith("api/"):
        assert r.request.headers["authorization"]=="Bearer fixture"
        if path=="api/packet":
            return r.fulfill(json={"packet_id":"fixture-overnight","pending_orders":[{"side":"sell"}]})
        if path=="api/cards":
            assert r.request.post_data_json==fixture
            return r.fulfill(json={"status":"test_only"})
        if path=="api/me":
            return r.fulfill(json={"email":"test@example.com"})
        if path=="api/status":
            return r.fulfill(json={"worker_running":False,"cards":[],"events":[],"fills":[],"errors":[]})
        raise AssertionError(path)
    if path in ("","cloud.js","style.css","icon.svg","manifest.webmanifest"):
        return r.fulfill(path=ROOT/("web" if path in ("style.css","icon.svg") else "cloud-web")/(path or "index.html"))
    r.abort()


with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
    page=browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,
                          service_workers="block",user_agent="Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Safari/604.1")
    page.set_default_timeout(4000)
    page.on("pageerror",lambda e:print(str(e)))
    page.route("**/*",route)
    page.goto("https://reason.test/")
    page.get_by_text("Ready to sign in").wait_for()
    page.locator("#signin").tap()
    page.evaluate("""() => {
      Object.defineProperty(navigator,'clipboard',{value:{
        async write(items){
          const blob=await items[0].getType('text/plain');
          window.fixturePacket=JSON.parse(await blob.text())
        }
      }})
    }""")
    page.locator("#packet").tap()
    page.get_by_text("Private packet copied").wait_for()
    assert page.evaluate("window.fixturePacket.packet_id")=="fixture-overnight"
    page.locator("#card-input").fill(json.dumps(fixture))
    page.locator("#save").tap()
    page.get_by_text("Test passed. No changes.").wait_for()
    page.route("**/firebase-auth.js",lambda r:r.abort())
    page.reload()
    page.get_by_text("Connection failed").wait_for()
    page.locator("#retry").wait_for()
    page.unroute("**/firebase-auth.js")
    page.add_init_script("window.stallAuth=true")
    page.reload()
    page.get_by_text("Connection timed out",exact=False).wait_for(timeout=22000)
    page.locator("#retry").wait_for()
    assert page.locator("#desk").is_hidden()
    browser.close()
    print("Mobile shell, mocked sign-in, test paste and SDK failure recovery passed")
