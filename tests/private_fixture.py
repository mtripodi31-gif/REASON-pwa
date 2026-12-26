"""Standalone, disposable process. Never imported by the Cloud Run app."""
from pathlib import Path
import runpy
import socket
import sys
from reason import passkeys

if __name__ != "__main__":
    raise RuntimeError("Only run via deploy/private-fixture.sh")


def offline(event, args):
    if event in ("socket.connect", "socket.bind", "socket.getaddrinfo"):
        raise RuntimeError("No external sockets allowed in the fixture API")


sys.addaudithook(offline)
passkeys.RP = "reason-fixture.test"
passkeys.ORIGIN = "https://" + passkeys.RP
print("Private fixture at", passkeys.ORIGIN, "inside this test browser only", flush=True)
runpy.run_path(str(Path(__file__).with_name("passkey_browser.py")),run_name="__main__")
