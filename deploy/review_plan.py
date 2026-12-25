"""Offline release evidence checklist. No cloud client, credentials or release authority."""
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://reason.directlinemedical.app"
CHECKS = {"owner_review", "cloud_inspection", "cost_review", "ci", "paper_binding",
          "paused_and_reconciled", "rollback_rehearsal", "authenticated_readiness",
          "safari_passkey", "home_screen_passkey", "single_controller"}


def validate(plan, sha):
    fixed = {"project":"reason-512120", "origin":ORIGIN, "commit":sha,
             "execution":False, "momentum":False, "protocol":"reason.paper-protocol.v1"}
    images = {"candidate_image","previous_api_image","previous_worker_image"}
    if not isinstance(plan,dict) or set(plan)!=set(fixed)|images|{"traffic","evidence"}:
        raise ValueError("Unexpected or missing fields")
    if any(type(plan[k]) is not type(v) or plan[k]!=v for k,v in fixed.items()):
        raise ValueError("Wrong environment, revision, protocol or execution settings")
    for key in images:
        if not re.fullmatch(r"us-central1-docker[.]pkg[.]dev/reason-512120/reason/reason@sha256:[a-f0-9]{64}",plan[key]):
            raise ValueError("Record immutable REASON images")
    traffic=plan["traffic"]
    if (not isinstance(traffic,dict) or any(not re.fullmatch(r"reason-api-[a-z0-9-]+",k)
            or type(v) is not int or v<1 for k,v in traffic.items()) or sum(traffic.values())!=100):
        raise ValueError("Record original traffic split")
    evidence=plan["evidence"]
    if not isinstance(evidence,dict) or set(evidence)!=CHECKS:
        raise ValueError("Missing review evidence")
    for key,item in evidence.items():
        if (not isinstance(item,dict) or set(item)!={"ref","commit","origin"}
                or item["commit"]!=sha or item["origin"]!=ORIGIN
                or not re.fullmatch(r"[A-Za-z0-9_-]{6,100}",item["ref"])):
            raise ValueError("Invalid review record for "+key)


if __name__=="__main__":
    if len(sys.argv)!=2:
        sys.exit("Expected one local review plan")
    try:
        plan=json.loads(Path(sys.argv[1]).read_text())
        sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
        validate(plan,sha)
        if subprocess.check_output(["git","status","--porcelain"],cwd=ROOT):
            sys.exit("Review requires a clean checkout")
    except (OSError,TypeError,ValueError,subprocess.CalledProcessError) as error:
        sys.exit("Review blocked: "+type(error).__name__)
    print("Checklist format only. Evidence requires human verification. No authorization or deployment.")
