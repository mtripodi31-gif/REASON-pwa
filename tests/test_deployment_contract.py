from pathlib import Path

from reason.paper import PROTOCOL_VERSION


ROOT=Path(__file__).resolve().parent.parent


def test_full_deploy_pins_worker_and_api_to_digest_and_build_sha():
    script=(ROOT/'deploy'/'paper-execution.sh').read_text()
    assert 'git rev-parse HEAD' in script
    assert 'image_summary.fully_qualified_digest' in script
    assert 'REASON_BUILD_SHA=__BUILD_SHA__' in script
    assert '--no-traffic' in script and 'update-traffic' in script
    assert 'reason:paper-execution-0-3' not in script


def test_api_only_deploy_uses_immutable_digest_and_warns_about_protocol():
    script=(ROOT/'deploy'/'refresh-api-only.sh').read_text()
    assert 'image_summary.fully_qualified_digest' in script
    assert 'REASON_BUILD_SHA=' in script
    assert 'protocol-mismatch' in script
    assert '--no-traffic' in script and 'production traffic was unchanged' in script
    assert PROTOCOL_VERSION=='reason.paper-protocol.v1'
