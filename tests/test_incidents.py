from datetime import datetime, timedelta, timezone

from reason.incidents import evaluate_health


NOW=datetime(2026,11,29,15,0,tzinfo=timezone.utc)


def test_open_market_stale_worker_is_critical_and_server_aged():
    result=evaluate_health(worker={'at':(NOW-timedelta(seconds=60)).isoformat(),'status':'running'},
        snapshot={'at':(NOW-timedelta(seconds=130)).isoformat()},control={},errors=[],credentials_configured=True,market_open=True,now=NOW)
    by_key={item['dedupe_key']:item for item in result['incidents']}
    assert by_key['worker-stale']['severity']=='critical'
    assert by_key['snapshot-stale']['severity']=='critical'
    assert result['worker_age_seconds']==60 and result['server_time']==NOW.isoformat()


def test_uncertain_order_and_close_all_are_always_critical():
    result=evaluate_health(worker={'at':NOW.isoformat(),'status':'running'},snapshot={'at':NOW.isoformat()},
        control={'close_all':True,'entries_paused':True},errors=[{'order_uncertain':True}],credentials_configured=True,now=NOW)
    critical={item['dedupe_key'] for item in result['incidents'] if item['severity']=='critical'}
    assert {'close-all-pending','order-uncertain'}<=critical


def test_protocol_mismatch_is_critical():
    result=evaluate_health(worker={'at':NOW.isoformat(),'status':'running','protocol_version':'old'},snapshot={'at':NOW.isoformat()},
        control={},errors=[],credentials_configured=True,expected_protocol='new',now=NOW)
    incident=next(item for item in result['incidents'] if item['dedupe_key']=='protocol-mismatch')
    assert incident['severity']=='critical'
    missing=evaluate_health(worker={'at':NOW.isoformat(),'status':'running'},snapshot={'at':NOW.isoformat()},
        control={},errors=[],credentials_configured=True,expected_protocol='new',now=NOW)
    assert any(item['dedupe_key']=='protocol-mismatch' for item in missing['incidents'])
