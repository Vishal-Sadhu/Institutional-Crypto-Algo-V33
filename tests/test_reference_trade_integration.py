"""UNIT_TEST_ONLY fixtures; never substituted into real capture/replay evidence."""
from pathlib import Path
import tempfile

import polars as pl
import pytest
from hypothesis import given, settings, strategies as st

from replay.reference_trades import map_file, select_reference_trades, checked_path, coherent_reference_context, runtime_tmp_dir
from replay.events import CanonicalEvent
from features.math_checks import cvd_from_trades
from tools.phase5_capture import config, run_capture, validate_capture


@pytest.fixture
def directory():
    with tempfile.TemporaryDirectory(dir=runtime_tmp_dir(),prefix='unit_reference_') as path:
        yield Path(path)


def write(root,venue='binance',*,event=1000,receive=1100,**overrides):
    folder=root/'normalized'/venue/('futures_aggtrades' if venue=='binance' else 'trades')
    folder.mkdir(parents=True,exist_ok=True)
    rows=[dict(source_venue=venue,symbol='BTCUSDT',instrument_id='BTCUSDT',instrument_type='perpetual',
          event_type='trade',data_status='REAL',proxy_only=True,live_signal_allowed=False,
          event_timestamp_utc=event,receive_timestamp_utc=receive,trade_id='10',side='buy',price=100.0,
          size=2.0,contract_multiplier=None,**overrides)]
    path=folder/'sample.parquet'; pl.DataFrame(rows).write_parquet(path); return path


def test_real_mapping_preserves_clocks_permissions_and_units(directory):
    path=write(directory)
    events,report=map_file(path,venue='binance')
    e=events[0]
    assert (e.venue,e.instrument,e.event_timestamp,e.receive_timestamp)==('binance','BTCUSDT',1000,1100)
    assert e.payload['proxy_only'] is True and e.payload['live_signal_allowed'] is False
    assert e.payload['quantity_asset']=='BTC' and e.payload['execution_allowed'] is False
    assert cvd_from_trades([e.as_row()]).cvd==2.0
    assert report['quantity_unit']=='base'


@pytest.mark.parametrize('field,value', [('source_venue','delta'),('instrument_type','inverse'),
    ('instrument_id','ETHUSDT'),('data_status','SYNTHETIC'),('side','unknown'),('price',float('inf')),
    ('contract_multiplier',100.0),('contract_type_raw','inverse')])
def test_invalid_reference_contract_is_rejected(directory,field,value):
    path=write(directory)
    frame=pl.read_parquet(path).with_columns(pl.lit(value).alias(field)); frame.write_parquet(path)
    with pytest.raises(Exception): map_file(path,venue='binance')


def test_archive_receipt_is_not_backdated_or_admitted(directory):
    write(directory,event=1000,receive=100000)
    events,report=select_reference_trades(start_ms=100000,end_ms=100010,roots=[directory])
    assert not events and report['status']=='INSUFFICIENT_DATA'
    assert report['candidates'][0]['events']==1


def test_explicit_fallback_and_no_venue_mixing(directory):
    write(directory,event=1000,receive=100000)
    write(directory,'bybit',event=99900,receive=100000)
    events,report=select_reference_trades(start_ms=100000,end_ms=100010,roots=[directory])
    assert {e.venue for e in events}=={'bybit'}
    assert report['fallback_reason']=='NO_FRESH_PRIMARY_TRADES_IN_REQUESTED_WINDOW'
    write(directory,event=99900,receive=100000)
    events,report=select_reference_trades(start_ms=100000,end_ms=100010,roots=[directory])
    assert {e.venue for e in events}=={'binance'} and report['fallback_reason'] is None


def test_duplicate_identity_is_checked_and_deterministic(directory):
    path=write(directory); frame=pl.read_parquet(path)
    pl.concat([frame,frame]).write_parquet(path)
    events,report=map_file(path,venue='binance')
    assert len(events)==1 and report['duplicates']==1
    pl.concat([frame,frame.with_columns(pl.lit(3.0).alias('size'))]).write_parquet(path)
    with pytest.raises(ValueError,match='conflicting duplicate'): map_file(path,venue='binance')


def test_future_receipt_contract_rejected(directory):
    path=write(directory,event=2000,receive=1000)
    with pytest.raises(ValueError,match='clocks not repaired'): map_file(path,venue='binance')


@given(st.integers(min_value=0,max_value=20000))
@settings(deadline=None)  # File I/O property, not a filesystem latency benchmark.
def test_never_use_tape_before_actual_receipt(lag):
    with tempfile.TemporaryDirectory(dir=runtime_tmp_dir(),prefix='unit_pit_') as name:
        root=Path(name); write(root,event=1000,receive=1001+lag)
        events,_=select_reference_trades(start_ms=1000,end_ms=1000,roots=[root])
        assert events==[]


def test_capture_configuration_and_invalid_duration(directory):
    cfg=config(directory)
    assert list(cfg['assets'])==['BTC'] and cfg['coverage']['chain_interval_s']==3.0
    assert str(directory) in cfg['project_manifest_dir']
    for seconds in (0,9,901):
        with pytest.raises(ValueError): run_capture(directory/'unused',seconds)


def test_discovery_rejects_outside_authorized_roots():
    with pytest.raises(ValueError): checked_path(Path('Z:/outside'))


def test_missing_capture_channels_are_insufficient(directory):
    result=validate_capture(directory)
    assert result['status']=='INSUFFICIENT_DATA' and result['phase5_acceptance']=='BLOCKED'
    assert result['reason']=='MISSING_DERIBIT_OR_DELTA_CAPTURE'


def test_raw_capture_alignment_never_invents_chain_event_time(directory):
    # UNIT_TEST_ONLY tiny 3-channel fixture; no market-data claims.
    write(directory/'reference',event=1000,receive=1100)
    for folder,rows in [
        ('l2/normalized/delta/l2_orderbook', [dict(symbol='BTCUSD',event_timestamp_utc=1000,
                                                receive_timestamp_utc=1100)]),
        ('live/normalized/deribit/options_chain', [dict(symbol='BTC-X',underlying='BTC',
                  event_timestamp_utc=None,receive_timestamp_utc=1100)])]:
        path=directory/folder; path.mkdir(parents=True)
        pl.DataFrame(rows,schema_overrides={'event_timestamp_utc':pl.Int64}).write_parquet(path/'sample.parquet')
    result=validate_capture(directory)
    assert result['receive_fresh_three_channel_decisions']==1
    assert result['missing_chain_event_contract'] is True
    assert result['genuine_complete_three_pillar_overlap_ms']==0
    assert result['cvd']['consistent'] is True
    assert result['phase5_acceptance']=='BLOCKED'


def test_fallback_cannot_borrow_primary_oi_or_funding():
    # UNIT_TEST_ONLY venue-context guard, no market claims.
    rows=[CanonicalEvent(1000,1000,v,'BTCUSDT',kind,0,f'{v}:{kind}',{})
          for v in ('binance','bybit') for kind in ('FUNDING','OPEN_INTEREST')]
    assert {e.venue for e in coherent_reference_context(rows,'bybit')}=={'bybit'}
    assert coherent_reference_context(rows,None)==rows


def test_runtime_tmp_default_stays_in_project(monkeypatch):
    from replay.reference_trades import PROJECT
    monkeypatch.delenv('V33_RUNTIME_TMP', raising=False)
    assert runtime_tmp_dir() == (PROJECT/'tmp').resolve()


def test_runtime_tmp_override_and_invalid_paths(directory, monkeypatch):
    scratch=directory/'scratch'
    monkeypatch.setenv('V33_RUNTIME_TMP', str(scratch))
    assert runtime_tmp_dir() == scratch.resolve() and scratch.is_dir()
    for invalid in ('relative/tmp', str(directory.anchor), ''):
        monkeypatch.setenv('V33_RUNTIME_TMP', invalid)
        with pytest.raises(ValueError):
            runtime_tmp_dir()


def test_capture_workers_inherit_scratch_and_paper_guards(directory, monkeypatch):
    import tools.phase5_capture as capture
    scratch=directory/'scratch'
    monkeypatch.setenv('V33_RUNTIME_TMP', str(scratch))
    # UNIT_TEST_ONLY: no collectors or network run. Resource guard remains active
    # with a bounded fixture root, and worker environment is observed at Popen.
    monkeypatch.setattr(capture, 'RESOURCE', directory)
    observed=[]
    class Process:
        returncode=0
        def poll(self): return 0
        def wait(self, timeout): return 0
    def popen(args, **kwargs):
        observed.append(kwargs['env'])
        return Process()
    monkeypatch.setattr(capture.subprocess, 'Popen', popen)
    monkeypatch.setattr(capture, 'validate_capture', lambda root: {'phase5_acceptance':'BLOCKED'})
    capture.run_capture(directory/'new_capture', 10)
    assert len(observed)==3
    for env in observed:
        assert env['TEMP']==env['TMP']==env['V33_RUNTIME_TMP']==str(scratch.resolve())
        assert env['V32_EXECUTION_MODE']=='PAPER' and env['V32_LIVE_CONFIRM']==''


def test_invalid_scratch_refuses_capture_before_creation(directory, monkeypatch):
    import tools.phase5_capture as capture
    monkeypatch.setattr(capture, 'RESOURCE', directory)
    monkeypatch.setenv('V33_RUNTIME_TMP', 'relative/tmp')
    root=directory/'must_not_exist'
    with pytest.raises(ValueError):
        capture.run_capture(root, 10)
    assert not root.exists()
