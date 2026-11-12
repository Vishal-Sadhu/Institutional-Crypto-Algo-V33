"""Bounded public-data capture, reusing Phase 2 collectors; never creates orders.

Default 30 seconds is a wiring smoke, not Phase 5 acceptance. Maximum 900 seconds.
Each worker has an outer deadline and writes to a new run on D:.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/'tools'))

from replay.reference_trades import RESOURCE, checked_path, runtime_tmp_dir
from storage.phase2.lake import Lake, RawWriter, NormalizedWriter, load_config
from storage.phase2 import sources
from storage.phase2.reference_pagination import checked_page, ContinuityError
from phase2_pipeline import Pipeline, ClockState, HttpClient, _meta


def save(path, value):
    Path(path).write_text(json.dumps(value,indent=2,default=str),encoding='utf-8')


def config(root):
    cfg = load_config()
    cfg['data_lake_root'] = str(root)
    cfg['project_manifest_dir'] = str(root/'manifests')
    cfg['project_report_dir'] = str(root/'reports')
    cfg['assets'] = {'BTC':cfg['assets']['BTC']}
    cfg['coverage']['chain_interval_s'] = 3.0
    cfg['http'].update(timeout_s=4.0,retries=1,min_interval_s=0.25)
    return cfg


def reference_capture(root, seconds):
    """Reference capture with a verified Binance forward cursor, not moving tails.

    Retrieval receipt is real availability. This does not claim lossless WS tape.
    Whole-run fallback is explicit and never combines venue quantities.
    """
    lake=Lake(config(root)); lake.init()
    # At most 80 aggTrade requests/minute (weight 20 each), below 2400 weight/min.
    clock=ClockState(); client=HttpClient(clock,timeout_s=4,retries=1,min_interval_s=0.75)
    # Keep local UTC receipt unchanged. HTTP Date calibration is diagnostic only.
    # fetch() may calibrate its ClockState, so actual wall receipt is stamped below.
    rows=[]; raw={}; writers={}; contracts={}; errors=[]; selected=None; reason=None
    deadline=time.monotonic()+seconds
    seen={}; duplicates=0; gap_ids=0; conflicts=0; last_id=None; last_success=None; observations=[]
    cursor=None; pages=0; continuity_errors=[]; empty_pages=0
    for venue in ('binance','bybit'):
        try:
            url=('https://fapi.binance.com/fapi/v1/exchangeInfo' if venue=='binance' else
                 'https://api.bybit.com/v5/market/instruments-info?category=linear&symbol=BTCUSDT')
            fetch=client.fetch(url); receipt=int(time.time()*1000)
            products=(fetch.payload['symbols'] if venue=='binance' else fetch.payload['result']['list'])
            product=next(p for p in products if p['symbol']=='BTCUSDT')
            if (product.get('baseAsset',product.get('baseCoin'))!='BTC' or
                product.get('quoteAsset',product.get('quoteCoin'))!='USDT' or
                product.get('contractType') not in ('PERPETUAL','LinearPerpetual')):
                raise ValueError('unverified BTCUSDT linear perpetual specification')
            contracts[venue]={'endpoint':url,'receive_timestamp_utc':receipt,'product':product,
                              'quantity_unit':'base','quantity_asset':'BTC','execution_allowed':False}
            dataset='futures_aggtrades' if venue=='binance' else 'trades'
            writer=RawWriter(lake,venue,dataset); writers[venue]=writer
            writer.append_json(fetch.payload,endpoint=url,fetched_at_ms=receipt,meta={'kind':'contract_specification',**_meta(fetch)})
            selected=venue
            # A valid product response is not proof the tape endpoint works.
            tape_url=('https://fapi.binance.com/fapi/v1/aggTrades?symbol=BTCUSDT&limit=1000' if venue=='binance' else
                      'https://api.bybit.com/v5/market/recent-trade?category=linear&symbol=BTCUSDT&limit=1000')
            first=client.fetch(tape_url)
            first_items=first.payload if venue=='binance' else first.payload['result']['list']
            if not first_items:
                raise ValueError('empty reference tape response')
            break
        except Exception as exc:
            errors.append({'venue':venue,'stage':'readiness','error':str(exc)})
            selected=None
            reason='BINANCE_PRIMARY_UNAVAILABLE; EXPLICIT_BYBIT_FALLBACK'
    while selected and time.monotonic()<deadline:
        response_full=False
        try:
            request_cursor=cursor if selected=='binance' and first is None else None
            request_url=tape_url+(f'&fromId={request_cursor}' if request_cursor is not None else '')
            fetch=first if first is not None else client.fetch(request_url)
            first=None
            receipt=fetch.local_receive_ms; mono=time.monotonic_ns()
            record=writers[selected].append_json(fetch.payload,endpoint=request_url,fetched_at_ms=receipt,
                       meta={**_meta(fetch),'actual_local_receive_ms':receipt,'receive_monotonic_ns':mono,
                             'request_from_id':request_cursor,'pagination':'INCLUSIVE_FORWARD_CURSOR' if selected=='binance' else 'BYBIT_RECENT_SNAPSHOT',
                             'clock_offset_applied_ms':0,'clock_offset_status':'UNMEASURED_LOCAL_UTC',
                             'role':'GLOBAL_PERP_REFERENCE','reference_only':True,'execution_allowed':False})
            if selected=='binance':
                page=checked_page(fetch.payload,from_id=request_cursor)
                pages+=1
                duplicates+=page.duplicates
                response_full=len(page.rows)==1000
                empty_pages+=not bool(page.rows)
                cursor=page.next_id
                items=[[p['a'],p['p'],p['q'],p['f'],p['l'],p['T'],p['m']] for p in page.rows]
                normalized=sources.normalize_binance_aggtrades(items,symbol='BTCUSDT',target_symbol='BTCUSD',
                                       receive_ts=receipt,endpoint=request_url)
            else:
                normalized=sources.normalize_bybit_trades(fetch.payload['result']['list'],symbol='BTCUSDT',
                                       target_symbol='BTCUSD',receive_ts=receipt,endpoint=tape_url)
            new=0
            # Cursor progression uses aggregate IDs, independently of timestamp
            # ordering. Canonical replay later orders events by its own contract.
            order_key=(lambda r:int(r['trade_id'])) if selected=='binance' else (lambda r:(r['event_timestamp_utc'],r['trade_id']))
            for row in sorted(normalized,key=order_key):
                key=row['trade_id']
                if key in seen:
                    signature=(row['event_timestamp_utc'],row['price'],row['size'],row['side'])
                    if seen[key]!=signature:
                        conflicts+=1
                        raise ValueError('conflicting duplicate reference trade ID')
                    duplicates+=1; continue
                seen[key]=(row['event_timestamp_utc'],row['price'],row['size'],row['side']); new+=1
                if selected=='binance':
                    identity=int(key)
                    if last_id is not None and identity>last_id+1: gap_ids+=identity-last_id-1
                    last_id=max(identity,last_id if last_id is not None else identity)
                # These are NEW native reference captures under DEC-017, never
                # permission changes to the old historical proxy artifacts.
                row.update(proxy_only=False,live_signal_allowed=True,target_venue=None,target_instrument=None,
                           mapping_reason='DEC-017 native reference observation; execution prohibited',
                           contract_multiplier=1.0,contract_type_raw='linear',quote_currency='USDT',settlement_currency='USDT',
                           unit_conversion_method='native BTC quantity; no Delta contract conversion',
                           source_payload_sha256=record['payload_sha256'])
                row['data_status']='REAL'
                rows.append(row)
            observations.append({'receive_ms':receipt,'new_trades':new,
                                 'request_from_id':request_cursor,'next_from_id':cursor,
                                 'response_rows':len(normalized),
                                 'newest_trade_age_ms':None if not normalized else receipt-max(r['event_timestamp_utc'] for r in normalized),
                                 'http_poll_gap_ms':
                                 None if last_success is None else receipt-last_success})
            last_success=receipt
        except ContinuityError as exc:
            # No fast-forward, inferred ID skip or guessed trade. The raw response
            # remains immutable; stop this segment and quarantine its derived rows.
            continuity_errors.append(str(exc))
            errors.append({'venue':selected,'stage':'continuity','error':str(exc)})
            break
        except Exception as exc:
            errors.append({'venue':selected,'stage':'poll','at_ms':int(time.time()*1000),'error':str(exc)})
        # Full Binance pages mean catch-up work remains. The shared client rate
        # limiter still applies, including retries. Partial/empty pages back off.
        pause=0.0 if selected=='binance' and response_full else 1.0
        time.sleep(min(pause,max(0,deadline-time.monotonic())))
    for venue,writer in writers.items(): raw[venue]=writer.finalize()
    normalized_result=None
    if rows:
        for row in rows:
            row['source_file']=raw[selected]['jsonl_path']
            if gap_ids or conflicts or continuity_errors:
                row['data_quality_flags']=['REFERENCE_TAPE_GAP_OR_CONFLICT']
                row['data_status']='INVALID'
        normalized_result=NormalizedWriter(lake).write(rows,venue=selected,
                          dataset='futures_aggtrades' if selected=='binance' else 'trades')
    return {'status':'CAPTURED' if rows else 'INSUFFICIENT_DATA','selected_venue':selected,
            'fallback_reason':reason if selected=='bybit' else None,'mixed_venues':False,
            'rows':len(rows),'duplicates_dropped':duplicates,'duplicate_conflicts':conflicts,'aggregate_ids_missing':gap_ids,
            'pagination':{'pages':pages,'next_from_id':cursor,'empty_pages':empty_pages,
                          'unresolved_intervals':continuity_errors,'initial_prefix':'OUTSIDE_CAPTURE; NOT_INFERRED',
                          'tail':'NO_CLAIM_AFTER_LAST_RETURNED_TRADE'},
            'stale_polls':sum(o['newest_trade_age_ms'] is not None and o['newest_trade_age_ms']>5000 for o in observations),
            'poll_gaps_over_5s':sum(o['http_poll_gap_ms'] is not None and o['http_poll_gap_ms']>5000 for o in observations),
            'completeness':('CHECKED_AGGREGATE_ID_RANGE; no claim outside observed bounds' if selected=='binance' else 'UNKNOWN_REST_SNAPSHOT'),
            'clock':clock.summary(),'receipt_clock':'RAW_LOCAL_UTC_UNSHIFTED; offset not assumed measured',
            'contracts':contracts,'raw':raw,'normalized':normalized_result,'observations':observations,'errors':errors}


def worker(kind, root, seconds):
    root.mkdir(parents=True,exist_ok=False)
    if kind=='reference': result=reference_capture(root,seconds)
    else:
        pipeline=Pipeline(config(root))
        result=pipeline.live(seconds) if kind=='live' else pipeline.l2(seconds)
    save(root/'worker_result.json',result)


def validate_capture(root: Path):
    """Measure raw clock/availability overlap without repairing any timestamp."""
    import polars as pl
    import pyarrow as pa
    from storage.phase2.pit import asof_join, join_summary
    from replay.reference_trades import select_reference_trades
    from features.math_checks import cvd_from_trades
    import duckdb

    def read(pattern, predicate):
        frames=[pl.read_parquet(p) for p in root.glob(pattern)]
        return pl.concat(frames,how='diagonal_relaxed').filter(predicate) if frames else None

    book=read('l2/normalized/delta/l2_orderbook/**/*.parquet',pl.col('symbol')=='BTCUSD')
    options=read('live/normalized/deribit/options_chain/**/*.parquet',pl.col('underlying')=='BTC')
    result={'status':'INSUFFICIENT_DATA','phase5_acceptance':'BLOCKED',
            'duration_requirement_s':600,'capture_data_root':str(root),'channels':{},
            'timestamp_transformations_applied':False}
    for name,frame in [('delta_l2',book),('deribit_options',options)]:
        result['channels'][name]={'rows':0 if frame is None else frame.height}
        if frame is not None and not frame.is_empty():
            result['channels'][name].update(receive_min_ms=frame['receive_timestamp_utc'].min(),
                receive_max_ms=frame['receive_timestamp_utc'].max(),
                missing_event_time=frame['event_timestamp_utc'].null_count(),
                future_event_rows=frame.filter(pl.col('event_timestamp_utc')>pl.col('receive_timestamp_utc')).height)
    if book is None or options is None or book.is_empty() or options.is_empty():
        result['reason']='MISSING_DERIBIT_OR_DELTA_CAPTURE'
        return result
    start=max(book['receive_timestamp_utc'].min(),options['receive_timestamp_utc'].min())
    end=min(book['receive_timestamp_utc'].max(),options['receive_timestamp_utc'].max())
    result['options_book_range_intersection']={'start_ms':start,'end_ms':end,'duration_ms':max(0,end-start)}
    if end<start:
        result['reason']='NO_OPTIONS_BOOK_RECEIPT_INTERSECTION'
        return result
    reference,admission=select_reference_trades(start_ms=start,end_ms=end,roots=[root/'reference'])
    result['reference_admission']=admission
    result['reference_events']=len(reference)
    if not reference:
        result['reason']='NO_FRESH_REFERENCE_TRADES_IN_CONCURRENT_WINDOW'
        return result
    ref=pl.DataFrame([{'event_timestamp_utc':e.event_timestamp,'receive_timestamp_utc':e.receive_timestamp,
                       'trade_id':e.payload['trade_id'],'size':e.payload['size'],
                       'aggressor':e.payload['aggressor']} for e in reference])
    range_start=max(start,ref['receive_timestamp_utc'].min())
    range_end=min(end,ref['receive_timestamp_utc'].max())
    result['three_channel_receipt_range_intersection']={
        'start_ms':range_start,'end_ms':range_end,'duration_ms':max(0,range_end-range_start),
        'meaning':'Observed receipt ranges only; not complete venue-event-time or continuous valid coverage'}
    stamps=list(range(start,end+1,5000))
    left=pa.table({'decision_timestamp_utc':stamps})
    channel_status={}
    for name,frame,age in [('reference',ref,5000),('delta_l2',book,2000),('deribit_options',options,5000)]:
        right=frame.select('event_timestamp_utc','receive_timestamp_utc').unique().sort('receive_timestamp_utc')
        joined=asof_join(left,right.to_arrow(),max_age_ms=age)
        result['channels'].setdefault(name,{})['pit']=join_summary(joined)
        channel_status[name]=joined['join_status'].to_pylist()
        independent=pl.from_arrow(left).sort('decision_timestamp_utc').join_asof(right,
                    left_on='decision_timestamp_utc',right_on='receive_timestamp_utc',strategy='backward')
        assert joined['r_receive_timestamp_utc'].to_pylist()==independent['receive_timestamp_utc'].to_list()
    result['receive_fresh_three_channel_decisions']=sum(all(channel_status[n][i]=='JOINED' for n in channel_status)
                                                       for i in range(len(stamps)))
    result['decision_count']=len(stamps)
    # A chain without vendor event time is not complete institutional event-time evidence.
    result['genuine_complete_three_pillar_overlap_ms']=0
    result['missing_chain_event_contract']=options['event_timestamp_utc'].null_count()>0
    if result['missing_chain_event_contract']:
        result['reason']='DERIBIT_VENDOR_EVENT_TIME_UNAVAILABLE; SHORT_CAPTURE_OR_OTHER_GATES_UNVERIFIED'
    else:
        result['reason']='FULL_DURATION_OI_FUNDING_AND_CONTINUITY_GATES_NOT_YET_VALIDATED'
    cvd=cvd_from_trades([e.as_row() for e in reference],decision_ts=end)
    con=duckdb.connect()
    try:
        con.register('trades',ref.to_arrow())
        independent=con.execute("SELECT sum(CASE WHEN aggressor='BUY' THEN cast(size AS DECIMAL(38,12)) ELSE -cast(size AS DECIMAL(38,12)) END) FROM trades").fetchone()[0]
    finally: con.close()
    result['cvd']={'production':cvd.cvd,'independent_decimal':str(independent),
                   'abs_diff':None if cvd.cvd is None or independent is None else abs(cvd.cvd-float(independent)),
                   'unit':'native BTC quantity; reference only'}
    result['cvd']['consistent']=result['cvd']['abs_diff'] is not None and result['cvd']['abs_diff']<=1e-8
    return result


def run_capture(root: Path, seconds: int):
    root=checked_path(root)
    if not root.is_relative_to(RESOURCE.resolve()) or not 10<=seconds<=900:
        raise ValueError('capture must use a NEW D: directory and 10..900 seconds')
    scratch=runtime_tmp_dir()
    root.mkdir(parents=True,exist_ok=False)
    jobs=[]; handles=[]; deadline=time.monotonic()+seconds+120
    try:
        for kind in ('live','l2','reference'):
            log=(root/f'{kind}.log').open('w',encoding='utf-8'); handles.append(log)
            env=dict(os.environ,V32_EXECUTION_MODE='PAPER',V32_LIVE_CONFIRM='',PYTHONDONTWRITEBYTECODE='1',
                     TEMP=str(scratch),TMP=str(scratch),V33_RUNTIME_TMP=str(scratch),PYTHONIOENCODING='utf-8')
            process=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--worker',kind,
                     '--root',str(root/kind),'--seconds',str(seconds)],stdout=log,stderr=subprocess.STDOUT,
                     env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            jobs.append((kind,process))
        while any(p.poll() is None for _,p in jobs) and time.monotonic()<deadline:
            time.sleep(0.25)
    finally:
        for _,process in jobs:
            if process.poll() is None:
                if os.name=='nt': subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True,check=False)
                else: process.kill()
            process.wait(timeout=15)
        for handle in handles: handle.close()
    outcomes={kind:{'returncode':p.returncode,'result_path':str(root/kind/'worker_result.json'),
                    'result_exists':(root/kind/'worker_result.json').exists()} for kind,p in jobs}
    save(root/'capture_result.json',{'seconds':seconds,'workers':outcomes,
         'status':'INSUFFICIENT_DATA','acceptance':'BLOCKED until independent clock/coverage/PIT/CVD validation',
         'orders_allowed':False,'description':'Independent bounded collectors run concurrently; timestamps never shifted to create overlap'})
    save(root/'alignment_result.json',validate_capture(root))
    return outcomes


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--seconds',type=int,default=30)
    parser.add_argument('--worker',choices=('live','l2','reference'),help=argparse.SUPPRESS)
    args=parser.parse_args()
    root=checked_path(args.root)
    if not root.is_relative_to(RESOURCE.resolve()) or not 10<=args.seconds<=900:
        parser.error('use D: resource storage and 10..900 seconds')
    if args.worker: worker(args.worker,root,args.seconds)
    else: print(json.dumps(run_capture(root,args.seconds),indent=2))


if __name__=='__main__': main()
