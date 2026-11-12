"""Binance aggregate-ID cursors; numerical holes require evidence, never invention.

An ID interval is a pagination contract, not an inference that every integer is a
market execution. If the server cannot supply it, fail closed and retain raw data.
Raw trade IDs f/l and Bybit cross-sequences are not aggregate cursor IDs.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence


class ContinuityError(ValueError):
    pass


@dataclass(frozen=True)
class CheckedPage:
    rows: tuple[dict[str, Any], ...]
    next_id: int | None
    duplicates: int


def checked_page(rows: Sequence[Mapping[str, Any]], *, from_id: int | None,
                 limit: int = 1000) -> CheckedPage:
    if not 1 <= limit <= 1000 or (from_id is not None and from_id < 0):
        raise ValueError('invalid pagination bound')
    if not isinstance(rows, (list, tuple)) or len(rows) > limit:
        raise ContinuityError('unexpected aggregate response shape/limit')
    unique: dict[int, dict[str, Any]] = {}
    duplicates = 0
    for raw in rows:
        if not isinstance(raw, Mapping):
            raise ContinuityError('invalid aggregate row shape')
        if isinstance(raw.get('a'), bool) or not isinstance(raw.get('a'), int) or raw['a'] < 0:
            raise ContinuityError('invalid aggregate ID')
        if not {'a','T','p','q','m','f','l'} <= raw.keys() or not isinstance(raw['m'], bool):
            raise ContinuityError('missing aggregate trade contract')
        identity = raw['a']
        if from_id is not None and identity < from_id:
            raise ContinuityError('response ignored inclusive fromId cursor')
        row = dict(raw)
        if identity in unique:
            if unique[identity] != row:
                raise ContinuityError('conflicting aggregate ID inside response')
            duplicates += 1
        unique[identity] = row
    ids = sorted(unique)
    if ids:
        if from_id is not None and ids[0] != from_id:
            raise ContinuityError(f'unresolved aggregate interval starts at {from_id}; server returned {ids[0]}')
        for before, after in zip(ids, ids[1:]):
            if after != before + 1:
                raise ContinuityError(f'unresolved aggregate interval {before+1}..{after-1}')
    return CheckedPage(tuple(unique[i] for i in ids), ids[-1]+1 if ids else from_id, duplicates)


def recover_interval(fetch, *, start_id: int, end_id: int, max_pages: int = 16) -> dict[str, Any]:
    """Bounded forensic/page recovery; fetch must persist actual receipt/provenance.

    Retrospectively recovered rows never acquire original historical receipt times.
    A per-request transport timeout/rate limiter belongs to the supplied client.
    """
    if start_id < 0 or end_id < start_id or not 1 <= max_pages <= 32:
        raise ValueError('invalid recovery bounds')
    cursor = start_id
    found = []
    for page_number in range(max_pages):
        limit = min(1000, end_id-cursor+1)
        page = checked_page(fetch(cursor, limit), from_id=cursor, limit=limit)
        if not page.rows:
            return {'status':'INSUFFICIENT_DATA','rows':found,'next_id':cursor,'pages':page_number+1}
        if page.rows[-1]['a'] > end_id:
            raise ContinuityError('server exceeded requested recovery interval')
        found.extend(page.rows)
        cursor = page.next_id
        if cursor > end_id:
            return {'status':'VERIFIED_INTERVAL','rows':found,'next_id':cursor,'pages':page_number+1}
    return {'status':'INSUFFICIENT_DATA','rows':found,'next_id':cursor,'pages':max_pages}
