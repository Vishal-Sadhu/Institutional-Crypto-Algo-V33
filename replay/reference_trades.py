"""Reference-only native linear trades. Never retime archives or borrow Delta flow."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, Iterable

import pandera.polars as pa
import polars as pl

from replay.events import CanonicalEvent, order_events

PROJECT = Path(__file__).resolve().parents[1]
RESOURCE = Path('D:/Crypto_Algo_Resources')
VENUES = ('binance', 'bybit')
PATTERNS = {'binance': ('binance/futures_aggtrades',),
            'bybit': ('bybit/trades',)}
# Native quantities are base-asset quantities for these explicitly named linear
# products, not Delta contracts. No missing multiplier is guessed for other products.
CONTRACTS = {
    ('binance', 'BTCUSDT'): ('BTC', 'https://github.com/binance/binance-public-data/blob/master/README.md'),
    ('binance', 'ETHUSDT'): ('ETH', 'https://github.com/binance/binance-public-data/blob/master/README.md'),
    ('bybit', 'BTCUSDT'): ('BTC', 'https://bybit-exchange.github.io/docs/v5/market/recent-trade'),
    ('bybit', 'ETHUSDT'): ('ETH', 'https://bybit-exchange.github.io/docs/v5/market/recent-trade'),
}
TRADE_SCHEMA = pa.DataFrameSchema({
    'event_timestamp_utc': pa.Column(pl.Int64, nullable=False),
    'receive_timestamp_utc': pa.Column(pl.Int64, nullable=False),
    'trade_id': pa.Column(pl.String, pa.Check.str_length(min_value=1)),
    'side': pa.Column(pl.String, pa.Check.isin(['buy', 'sell'])),
    'price': pa.Column(pl.Float64, pa.Check.gt(0)),
    'size': pa.Column(pl.Float64, pa.Check.ge(0)),
}, strict=False)


def checked_path(path: Path) -> Path:
    resolved = Path(path).resolve()
    if not any(resolved.is_relative_to(r.resolve()) for r in (PROJECT, RESOURCE)):
        raise ValueError(f'outside authorized roots: {path}')
    return resolved


def runtime_tmp_dir() -> Path:
    """Resolve V33_RUNTIME_TMP inside existing roots; never use OS/C: fallback.

    Only scratch storage is configurable. Capture destination and market-data
    provenance guards retain their independent, stricter checks.
    """
    configured = os.environ.get('V33_RUNTIME_TMP')
    path = Path(configured) if configured is not None else PROJECT / 'tmp'
    if not path.is_absolute():
        raise ValueError('V33_RUNTIME_TMP must be an absolute authorized path')
    path = checked_path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def discover(roots: Iterable[Path] | None = None) -> list[Path]:
    """Discover normalized tapes only; do not recursively inspect venvs or backups."""
    roots = roots if roots is not None else (RESOURCE/'data/phase2', RESOURCE/'tmp', PROJECT/'datasets')
    found: set[Path] = set()
    for root in roots:
        root = checked_path(root)
        if not root.exists():
            continue
        for patterns in PATTERNS.values():
            for pattern in patterns:
                for path in root.glob(f'**/normalized/{pattern}/**/*.parquet'):
                    found.add(checked_path(path))
        # Permit a caller to pass a normalized root directly.
        for patterns in PATTERNS.values():
            for pattern in patterns:
                for path in root.glob(f'{pattern}/**/*.parquet'):
                    found.add(checked_path(path))
    return sorted(found)


def map_file(path: Path, *, venue: str, symbol: str = 'BTCUSDT') -> tuple[list[CanonicalEvent], dict[str, Any]]:
    """Map real stored observations, including archival retrieval clocks, losslessly.

    Mapping does not establish live freshness. select_reference_trades separately
    admits only fresh, known rows into the decision interval.
    """
    path = checked_path(path)
    if (venue, symbol) not in CONTRACTS:
        raise ValueError('unsupported reference product/unit contract')
    frame = pl.read_parquet(path)
    required = {'source_venue','symbol','instrument_id','instrument_type','event_type',
                'data_status','proxy_only','live_signal_allowed','event_timestamp_utc',
                'receive_timestamp_utc','trade_id','side','price','size'}
    if not required <= set(frame.columns):
        raise ValueError(f'missing trade contract fields: {sorted(required-set(frame.columns))}')
    frame = frame.filter(pl.col('symbol') == symbol)
    if frame.is_empty():
        return [], {'path':str(path), 'rows':0}
    if frame.filter((pl.col('source_venue') != venue) | (pl.col('instrument_id') != symbol)
                    | (pl.col('instrument_type') != 'perpetual') | (pl.col('event_type') != 'trade')
                    | (pl.col('data_status') != 'REAL')).height:
        raise ValueError('venue/product/REAL provenance mismatch')
    if frame.select(pl.any_horizontal([pl.col(c).is_null() for c in
                    ('source_venue','instrument_id','instrument_type','event_type','data_status',
                     'proxy_only','live_signal_allowed')]).any()).item():
        raise ValueError('missing mandatory provenance')
    TRADE_SCHEMA.validate(frame, lazy=True)
    if frame.filter(~pl.col('price').is_finite() | ~pl.col('size').is_finite()
                    | (pl.col('event_timestamp_utc') > pl.col('receive_timestamp_utc'))).height:
        raise ValueError('non-finite values or receive precedes event; clocks not repaired')
    if 'contract_multiplier' in frame.columns and frame.filter(
            pl.col('contract_multiplier').is_not_null() & (pl.col('contract_multiplier') != 1.0)).height:
        raise ValueError('native base quantity must not be rescaled')
    if 'contract_type_raw' in frame.columns and frame.filter(
            pl.col('contract_type_raw').is_not_null() & ~pl.col('contract_type_raw').is_in(['linear','LinearPerpetual','PERPETUAL'])).height:
        raise ValueError('incompatible contract type')
    for field in ('quote_currency','settlement_currency'):
        if field in frame.columns and frame.filter(pl.col(field).is_not_null() & (pl.col(field)!='USDT')).height:
            raise ValueError('incompatible quote/settlement currency')
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    base, evidence = CONTRACTS[(venue,symbol)]
    events, seen = [], {}
    duplicates = 0
    for row in frame.sort(['receive_timestamp_utc','event_timestamp_utc','trade_id']).iter_rows(named=True):
        identity = row['trade_id']
        signature = (row['event_timestamp_utc'], row['price'], row['size'], row['side'])
        if identity in seen:
            if seen[identity] != signature:
                raise ValueError('conflicting duplicate trade ID')
            duplicates += 1
            continue
        seen[identity] = signature
        payload = dict(row)
        payload['raw_source_file'] = row.get('source_file')
        payload['original_source_row_id'] = row.get('source_row_id')
        payload.update(aggressor=row['side'].upper(), source_file=str(path), source_file_sha256=digest,
                       quantity_unit='base', quantity_asset=base, contract_type='linear',
                       unit_evidence=evidence, reference_only=True, execution_allowed=False,
                       original_sequence_id=row.get('sequence_id'))
        events.append(CanonicalEvent(int(row['event_timestamp_utc']),int(row['receive_timestamp_utc']),
                      venue,symbol,'TRADE',len(events),f'{venue}:{symbol}:{identity}',payload))
    ids = sorted(int(t) for t in seen) if venue=='binance' else []
    gaps = sum(max(0,b-a-1) for a,b in zip(ids,ids[1:]))
    return list(order_events(events)), {'path':str(path),'sha256':digest,'rows':frame.height,
            'events':len(events),'duplicates':duplicates,'aggregate_ids_missing_inside_sample':gaps if ids else None,
            'sequence_completeness':'AGGREGATE_ID_SAMPLE' if ids else 'UNKNOWN_REST_SNAPSHOT',
            'quantity_unit':'base','quantity_asset':base,'unit_evidence':evidence,
            'receipt_semantics':'original stored receipt; archives retain retrieval time'}


def select_reference_trades(*, start_ms: int, end_ms: int, max_age_ms: int = 5000,
                            roots: Iterable[Path] | None = None, symbol: str = 'BTCUSDT') -> tuple[list[CanonicalEvent], dict[str, Any]]:
    if end_ms < start_ms or max_age_ms < 0:
        raise ValueError('invalid decision interval')
    candidates = discover(roots)
    reports, selected = [], {v:[] for v in VENUES}
    for path in candidates:
        venue = next(v for v in VENUES if v in path.parts)
        try:
            events, report = map_file(path,venue=venue,symbol=symbol)
            # Both clocks are required. A recently downloaded archive is not a
            # fresh trade tape. Never move receipt backward to historical event time.
            eligible = [e for e in events if start_ms-max_age_ms <= e.receive_timestamp <= end_ms
                        and e.receive_timestamp-e.event_timestamp <= max_age_ms
                        and e.event_timestamp >= start_ms-max_age_ms]
            selected[venue].extend(eligible)
            report['eligible'] = len(eligible)
        except Exception as exc:
            report = {'path':str(path),'status':'REJECTED','error':f'{type(exc).__name__}: {exc}'}
        reports.append(report)
    venue = 'binance' if selected['binance'] else ('bybit' if selected['bybit'] else None)
    unique = {}
    for event in order_events(selected[venue] if venue else []):
        key = event.source_row_id
        if key in unique:
            old = unique[key]
            if (old.event_timestamp,old.payload['price'],old.payload['size'],old.payload['aggressor']) != (
                    event.event_timestamp,event.payload['price'],event.payload['size'],event.payload['aggressor']):
                raise ValueError('conflicting trade ID across files')
        else:
            unique[key] = event
    return list(unique.values()), {'selected_venue':venue,'fallback_reason':
            'NO_FRESH_PRIMARY_TRADES_IN_REQUESTED_WINDOW' if venue=='bybit' else None,
            'status':'REFERENCE_AVAILABLE' if venue else 'INSUFFICIENT_DATA',
            'candidates':reports,'events':len(unique),'mixed_venues':False}


def coherent_reference_context(events: list[CanonicalEvent], venue: str | None) -> list[CanonicalEvent]:
    """A fallback tape cannot silently borrow primary-venue OI/funding authority."""
    if venue is not None and venue not in VENUES:
        raise ValueError('invalid reference venue')
    if venue is None:
        return events
    return [e for e in events if e.event_type not in ('FUNDING','OPEN_INTEREST') or e.venue==venue]
