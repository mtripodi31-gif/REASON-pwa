import json
import os
from pathlib import Path
import subprocess
import pytest
from deploy.review_plan import CHECKS, ORIGIN, ROOT, validate
from reason.paper import PROTOCOL_VERSION


def plan():
    sha="a"*40
    image="us-central1-docker.pkg.dev/reason-512120/reason/reason@sha256:"+"b"*64
    return dict(project="reason-512120",origin=ORIGIN,commit=sha,execution=False,momentum=False,
                protocol=PROTOCOL_VERSION, candidate_image=image,previous_api_image=image,
                previous_worker_image=image,traffic={"reason-api-old":80,"reason-api-older":20},
                evidence={k:dict(ref="record-"+k,origin=ORIGIN,commit=sha) for k in CHECKS})


@pytest.fixture
def offline(tmp_path):
    log=tmp_path/"commands"
    for name in ("gcloud","firebase","curl","docker","jq","gsutil"):
        path=tmp_path/name
        path.write_text('#!/bin/sh\necho "$0" >> "$LOG"\nexit 91\n')
        path.chmod(0o700)
    def invoke(script,*args):
        return subprocess.run(["python3" if script.endswith(".py") else "bash","deploy/"+script,*args],
            cwd=ROOT,capture_output=True,text=True,input="STOPPED\n",timeout=10,
            env={"PATH":str(tmp_path)+":"+os.environ["PATH"],"LOG":str(log),"REASON_EXECUTION_ENABLED":"true"})
    yield invoke
    assert not log.exists()


@pytest.mark.parametrize("script",["paper-execution.sh","refresh-api-only.sh","cloud-foundation.sh",
                                  "connect-paper.sh","configure_firebase.py"])
def test_no_implicit_production(script,offline,tmp_path):
    bad=tmp_path/"wrong.json"
    bad.write_text(json.dumps(dict(plan(),execution=True)))
    for args in ((),("--no-traffic",),("--release",),("--release","reason-512120"),
                 ("--check-plan",),("--check-plan",str(bad)),("--check-plan",str(bad),"--promote")):
        assert offline(script,*args).returncode!=0


def test_review_plan_requires_evidence_and_exact_identity():
    p=plan()
    validate(p,p["commit"])
    for change in (dict(execution=True),dict(momentum=True),dict(origin="https://candidate.run.app"),
                   dict(candidate_image="latest"),dict(project="wrong"),dict(traffic={"reason-api-old":70}),
                   dict(evidence={"health":"200"}),dict(commit="b"*40),dict(promote=True)):
        with pytest.raises(ValueError):
            validate(dict(p,**change),p["commit"])
    for check in CHECKS:
        p=plan()
        p["evidence"][check]["origin"]="https://revision.run.app"
        with pytest.raises(ValueError):
            validate(p,p["commit"])


def test_fixture_path_is_local(offline):
    assert offline("fixture-smoke.sh","--release").returncode!=0
    result=offline("fixture-smoke.sh")
    assert result.returncode==0 and "OFFLINE FIXTURE ONLY" in result.stdout
