"""
tools/analyze_move.py -- Read-only Move Analysis Tool for the V3.3 PAPER Decision Journal.

Streams datasets/PHASE10_GEX_PAPER_SIGNALS.csv (or --journal override) row-by-row.
The entire file is NEVER loaded into RAM.
This tool NEVER writes to, truncates, or modifies the journal or any other file.

Columns sourced from execution/paper_journal.py::SIGNAL_FIELDS and
main_async.py::_log_signal (verified against the live CSV header, 34 657 rows).

Usage
-----
    # Human-readable report
    python tools/analyze_move.py \\
        --symbol BTC \\
        --start 2026-09-04T04:00:00+00:00 \\
        --end   2026-09-05T08:00:00+00:00

    # JSON output (pipe to jq, etc.)
    python tools/analyze_move.py \\
        --symbol ETH \\
        --start 2026-09-04T00:00:00+00:00 \\
        --end   2026-09-05T00:00:00+00:00 \\
        --json-output

    # Custom gap threshold
    python tools/analyze_move.py \\
        --symbol BTC \\
        --start 2026-09-04T04:00:00+00:00 \\
        --end   2026-09-05T08:00:00+00:00 \\
        --gap-threshold-seconds 30

Observations are stated as-is from the journal data.
No causal claims are made about why a move occurred.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import math
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Repository root -- resolved at import time; never used for writes.
# ---------------------------------------------------------------------------
_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_JOURNAL = _ROOT / "datasets" / "PHASE10_GEX_PAPER_SIGNALS.csv"
_DEFAULT_LIFECYCLE = _ROOT / "datasets" / "trade_lifecycle.sqlite3"
_DEFAULT_PRICE_REFERENCE = _ROOT / "datasets" / "V33_EXECUTION_REFERENCE_PRICES.csv"

# ---------------------------------------------------------------------------
# Column sets -- sourced directly from execution/paper_journal.py::SIGNAL_FIELDS
# ---------------------------------------------------------------------------

_COMPONENT_COLS: Tuple[str, ...] = (
    "component_gex",
    "component_cvd",
    "component_options_flow",
    "component_oi_funding",
    "component_liquidity",
    "component_structure",
    "component_order_flow",
    "component_vanna_charm",
    "component_xex",
    "component_footprint",
)

_SOURCE_COLS: Tuple[str, ...] = (
    "source_gex",
    "source_cvd",
    "source_options_flow",
    "source_oi_funding",
    "source_liquidity",
    "source_structure",
    "source_order_flow",
    "source_footprint",
    "source_liquidation",
)

# Boolean flag columns stored as 'True'/'False' strings in the CSV.
_BOOL_COLS: Tuple[str, ...] = ("gex_valid", "greeks_valid", "flip_valid")

_SCORE_COLS: Tuple[str, ...] = ("final_score", "raw_score")

_PRICE_COL = "spot_price"
_SCORE_THRESHOLD = 80.0


# ---------------------------------------------------------------------------
# Utility: termination
# ---------------------------------------------------------------------------

def _die(msg: str, code: int = 1) -> None:
    """Print an unambiguous error to stderr and exit."""
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


# ---------------------------------------------------------------------------
# Utility: timestamp parsing
# ---------------------------------------------------------------------------

def _parse_utc_timestamp(ts_str: str, param_name: str = "timestamp") -> datetime.datetime:
    """
    Parse an ISO 8601 timestamp string and return a UTC-normalised datetime.

    Raises ValueError
    -----------------
    - String cannot be parsed by fromisoformat.
    - String has no explicit timezone (naive timestamps are rejected).

    The caller (main) converts ValueError to _die().
    Tests call this function directly and catch ValueError.
    """
    if not ts_str or not ts_str.strip():
        raise ValueError(f"{param_name}: empty timestamp string.")

    ts = ts_str.strip()
    # Normalise trailing Z so fromisoformat works on all Python 3.7+
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"

    try:
        dt = datetime.datetime.fromisoformat(ts)
    except ValueError as exc:
        raise ValueError(
            f"{param_name}: cannot parse {ts_str!r}. "
            "Require ISO 8601 with explicit UTC offset, "
            "e.g. 2026-09-04T00:00:00+00:00"
        ) from exc

    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(
            f"{param_name}: {ts_str!r} carries no timezone. "
            "Timezone-aware UTC timestamps are required. "
            "Example: 2026-09-04T00:00:00+00:00"
        )

    return dt.astimezone(datetime.timezone.utc)


def _parse_row_timestamp(ts_str: str) -> Optional[datetime.datetime]:
    """
    Parse a timestamp from a CSV row.
    Returns a UTC datetime or None if parsing fails or the value is naive.
    """
    if not ts_str or not ts_str.strip():
        return None
    raw = ts_str.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(raw)
        if dt.tzinfo is None or dt.utcoffset() is None:
            return None
        return dt.astimezone(datetime.timezone.utc)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Utility: value parsing -- empty string is MISSING, never zero
# ---------------------------------------------------------------------------

def _parse_float(val: Optional[str]) -> Optional[float]:
    """
    Return a float for non-empty, parseable values.
    Returns None for empty strings, whitespace-only strings, or unparseable values.
    NEVER converts an empty field to 0.
    """
    if val is None:
        return None
    stripped = val.strip()
    if not stripped:
        return None
    try:
        return float(stripped)
    except (ValueError, TypeError):
        return None


def _parse_bool_str(val: Optional[str]) -> Optional[bool]:
    """Parse 'True' / 'False' CSV strings. Returns None for anything else."""
    stripped = (val or "").strip()
    if stripped == "True":
        return True
    if stripped == "False":
        return False
    return None


# ---------------------------------------------------------------------------
# Running statistics -- O(1) memory, no value list ever stored
# ---------------------------------------------------------------------------

class _NumStats:
    """Accumulate min / max / mean for a numeric column, one value at a time."""

    __slots__ = ("n", "_min", "_max", "_total")

    def __init__(self) -> None:
        self.n: int = 0
        self._min: float = math.inf
        self._max: float = -math.inf
        self._total: float = 0.0

    def add(self, v: float) -> None:
        self.n += 1
        if v < self._min:
            self._min = v
        if v > self._max:
            self._max = v
        self._total += v

    @property
    def min_val(self) -> Optional[float]:
        return self._min if self.n > 0 else None

    @property
    def max_val(self) -> Optional[float]:
        return self._max if self.n > 0 else None

    @property
    def avg(self) -> Optional[float]:
        return self._total / self.n if self.n > 0 else None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "n": self.n,
            "min": round(self._min, 8) if self.n > 0 else None,
            "max": round(self._max, 8) if self.n > 0 else None,
            "avg": round(self._total / self.n, 8) if self.n > 0 else None,
        }


# ---------------------------------------------------------------------------
# Core analysis -- single streaming pass, read-only
# ---------------------------------------------------------------------------

def _read_execution_price_move(
    path: Path,
    symbol: str,
    start_dt: datetime.datetime,
    end_dt: datetime.datetime,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "available": False, "path": str(path), "rows": 0,
        "start_price": None, "start_price_ts": None,
        "end_price": None, "end_price_ts": None,
        "absolute_move": None, "move_pct": None,
        "high_price": None, "high_price_ts": None,
        "low_price": None, "low_price_ts": None,
    }
    if not path.exists() or not path.is_file():
        return out
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            ts = _parse_row_timestamp(row.get("timestamp") or "")
            if ts is None or ts < start_dt or ts > end_dt:
                continue
            if (row.get("symbol") or "").strip().upper() != symbol:
                continue
            price = _parse_float(row.get("delta_execution_price"))
            if price is None or price <= 0:
                continue
            out["rows"] += 1
            iso = ts.isoformat()
            if out["start_price"] is None:
                out["start_price"], out["start_price_ts"] = price, iso
            out["end_price"], out["end_price_ts"] = price, iso
            if out["high_price"] is None or price > out["high_price"]:
                out["high_price"], out["high_price_ts"] = price, iso
            if out["low_price"] is None or price < out["low_price"]:
                out["low_price"], out["low_price_ts"] = price, iso
    if out["start_price"] is not None and out["end_price"] is not None:
        out["available"] = True
        out["absolute_move"] = round(out["end_price"] - out["start_price"], 8)
        out["move_pct"] = round(out["absolute_move"] / out["start_price"] * 100.0, 6)
    return out

def analyze(
    journal_path: Path,
    symbol: str,
    start_dt: datetime.datetime,
    end_dt: datetime.datetime,
    gap_threshold_s: float = 10.0,
    lifecycle_path: Optional[Path] = None,
    price_reference_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Stream the journal CSV and return a statistics dictionary.

    The journal file is opened once with mode 'r'.  No file is modified.
    Empty numeric fields are treated as MISSING throughout (never zero).

    Parameters
    ----------
    journal_path   : Absolute path to the signals CSV.
    symbol         : Asset symbol to filter (case-insensitive).
    start_dt       : Window start -- UTC, timezone-aware, inclusive.
    end_dt         : Window end   -- UTC, timezone-aware, inclusive.
    gap_threshold_s: Per-symbol gap threshold in seconds (default 10).

    Returns a dict suitable for JSON serialisation or human formatting.
    """
    symbol_upper = symbol.strip().upper()

    # -- counters and accumulators -------------------------------------------
    total_rows_all_symbols: int = 0
    malformed_skipped: int = 0
    total_for_symbol: int = 0
    usable: int = 0

    action_counter: Counter = Counter()
    decision_counter: Counter = Counter()
    reason_counter: Counter = Counter()
    bias_counter: Counter = Counter()
    regime_counter: Counter = Counter()
    gex_regime_counter: Counter = Counter()

    start_price: Optional[float] = None
    start_price_ts: Optional[str] = None
    end_price: Optional[float] = None
    end_price_ts: Optional[str] = None
    high_price: Optional[float] = None
    high_price_ts: Optional[str] = None
    low_price: Optional[float] = None
    low_price_ts: Optional[str] = None

    score_stats: Dict[str, _NumStats] = {c: _NumStats() for c in _SCORE_COLS}
    threshold_crossings: int = 0
    max_final_score: Optional[float] = None
    max_final_score_ts: Optional[str] = None

    component_stats: Dict[str, _NumStats] = {c: _NumStats() for c in _COMPONENT_COLS}
    source_counters: Dict[str, Counter] = {c: Counter() for c in _SOURCE_COLS}
    bool_counts: Dict[str, Dict[str, int]] = {
        c: {"True": 0, "False": 0, "missing": 0} for c in _BOOL_COLS
    }

    dq_stats = _NumStats()
    conf_gt0: int = 0
    conflict_gt0: int = 0

    prev_row_dt: Optional[datetime.datetime] = None
    gaps: List[Dict[str, Any]] = []

    # -- single streaming pass (read-only) -----------------------------------
    with journal_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)

        for raw_row in reader:
            # 1. Parse timestamp -- rows with unparseable timestamps are malformed
            row_dt = _parse_row_timestamp(raw_row.get("timestamp") or "")
            if row_dt is None:
                malformed_skipped += 1
                continue

            # 2. Time-window filter (count all-symbol total before symbol filter)
            if row_dt < start_dt or row_dt > end_dt:
                continue
            total_rows_all_symbols += 1

            # 3. Symbol filter
            if (raw_row.get("symbol") or "").strip().upper() != symbol_upper:
                continue

            total_for_symbol += 1
            usable += 1

            # 4. Price anchoring -- skip spot_price == 0.0 or missing
            spot_val = _parse_float(raw_row.get(_PRICE_COL))
            if spot_val is not None and spot_val > 0.0:
                if start_price is None:
                    start_price = spot_val
                    start_price_ts = row_dt.isoformat()
                end_price = spot_val
                end_price_ts = row_dt.isoformat()
                if high_price is None or spot_val > high_price:
                    high_price, high_price_ts = spot_val, row_dt.isoformat()
                if low_price is None or spot_val < low_price:
                    low_price, low_price_ts = spot_val, row_dt.isoformat()

            # 5. Categorical counters
            action = (raw_row.get("signal_action") or "").strip()
            if action:
                action_counter[action] += 1

            decision = (raw_row.get("decision") or "").strip()
            if decision:
                decision_counter[decision] += 1

            reason = (raw_row.get("reason") or "").strip()
            if reason:
                reason_counter[reason] += 1

            bias = (raw_row.get("bias") or "").strip()
            if bias:
                bias_counter[bias] += 1

            regime = (raw_row.get("regime") or "").strip()
            if regime:
                regime_counter[regime] += 1

            gex_regime = (raw_row.get("gex_regime") or "").strip()
            if gex_regime:
                gex_regime_counter[gex_regime] += 1

            # 6. Score statistics
            for col in _SCORE_COLS:
                v = _parse_float(raw_row.get(col))
                if v is not None:
                    score_stats[col].add(v)

            fs = _parse_float(raw_row.get("final_score"))
            if fs is not None and (max_final_score is None or fs > max_final_score):
                max_final_score, max_final_score_ts = fs, row_dt.isoformat()
            if fs is not None and fs >= _SCORE_THRESHOLD:
                threshold_crossings += 1

            # 7. Component scores
            for col in _COMPONENT_COLS:
                v = _parse_float(raw_row.get(col))
                if v is not None:
                    component_stats[col].add(v)

            # 8. Source status frequency
            for col in _SOURCE_COLS:
                v = (raw_row.get(col) or "").strip()
                if v:
                    source_counters[col][v] += 1

            # 9. Boolean validity flags
            for col in _BOOL_COLS:
                b = _parse_bool_str(raw_row.get(col))
                if b is True:
                    bool_counts[col]["True"] += 1
                elif b is False:
                    bool_counts[col]["False"] += 1
                else:
                    bool_counts[col]["missing"] += 1

            # 10. Data quality
            dq_v = _parse_float(raw_row.get("data_quality"))
            if dq_v is not None:
                dq_stats.add(dq_v)

            # 11. Cross-exchange
            conf_v = _parse_float(raw_row.get("confirmation"))
            if conf_v is not None and conf_v > 0.0:
                conf_gt0 += 1

            conflict_v = _parse_float(raw_row.get("conflict"))
            if conflict_v is not None and conflict_v > 0.0:
                conflict_gt0 += 1

            # 12. Gap detection (per-symbol, chronological order)
            if prev_row_dt is not None:
                gap_s = (row_dt - prev_row_dt).total_seconds()
                if gap_s > gap_threshold_s:
                    gaps.append({
                        "from": prev_row_dt.isoformat(),
                        "to": row_dt.isoformat(),
                        "duration_s": round(gap_s, 3),
                    })
            prev_row_dt = row_dt

    # -- price move -----------------------------------------------------------
    abs_move: Optional[float] = None
    move_pct: Optional[float] = None
    if start_price is not None and end_price is not None:
        abs_move = round(end_price - start_price, 8)
        move_pct = round((end_price - start_price) / start_price * 100.0, 6)

    execution_move = _read_execution_price_move(
        price_reference_path or _DEFAULT_PRICE_REFERENCE,
        symbol_upper, start_dt, end_dt,
    )
    lifecycle_start = execution_move.get("start_price") or start_price
    lifecycle_end = execution_move.get("end_price") or end_price
    lifecycle = _read_lifecycle(
        lifecycle_path or _DEFAULT_LIFECYCLE, symbol_upper, start_dt, end_dt,
        lifecycle_start, lifecycle_end,
    )
    return {
        "symbol": symbol_upper,
        "start_dt": start_dt.isoformat(),
        "end_dt": end_dt.isoformat(),
        "gap_threshold_s": gap_threshold_s,
        "journal_path": str(journal_path),
        "window": {
            "total_rows_all_symbols": total_rows_all_symbols,
            "malformed_skipped": malformed_skipped,
            "total_for_symbol": total_for_symbol,
            "usable": usable,
        },
        "price_move": {
            "start_price": start_price,
            "start_price_ts": start_price_ts,
            "end_price": end_price,
            "end_price_ts": end_price_ts,
            "absolute_move": abs_move,
            "move_pct": move_pct,
            "high_price": high_price,
            "high_price_ts": high_price_ts,
            "low_price": low_price,
            "low_price_ts": low_price_ts,
        },
        "execution_price_move": execution_move,
        "lifecycle": lifecycle,
        "action_counts": dict(action_counter),
        "decision_counts": dict(decision_counter),
        "bias_counts": dict(bias_counter),
        "regime_counts": dict(regime_counter),
        "gex_regime_counts": dict(gex_regime_counter),
        # Ordered list so JSON output is sorted by frequency
        "reason_frequency": [
            {"reason": r, "count": c}
            for r, c in reason_counter.most_common()
        ],
        "normalised_reason_frequency": [
            {"reason": r, "count": c}
            for r, c in Counter({
                key: sum(v for raw, v in reason_counter.items() if _normalise_reason(raw) == key)
                for key in {_normalise_reason(raw) for raw in reason_counter}
            }).most_common()
        ],
        "scores": {col: score_stats[col].as_dict() for col in _SCORE_COLS},
        "threshold_crossings_gte_80": threshold_crossings,
        "max_final_score_ts": max_final_score_ts,
        "components": {
            col: component_stats[col].as_dict() for col in _COMPONENT_COLS
        },
        "source_status": {
            col: dict(source_counters[col]) for col in _SOURCE_COLS
        },
        "validity_flags": {col: dict(bool_counts[col]) for col in _BOOL_COLS},
        "data_quality": dq_stats.as_dict(),
        "cross_exchange": {
            "confirmation_gt0": conf_gt0,
            "conflict_gt0": conflict_gt0,
        },
        "gaps": gaps,
    }


def _normalise_reason(reason: str) -> str:
    upper = (reason or "UNKNOWN").upper()
    if "DELTA" in upper and "STALE" in upper:
        return "DELTA_STALE"
    if "KILL" in upper:
        return "KILL_SWITCH_ACTIVE"
    if "SCORE" in upper:
        return "SCORE_BELOW_THRESHOLD"
    if "GEX" in upper and ("INVALID" in upper or "STALE" in upper):
        return "GEX_INVALID"
    if "FRESH" in upper or "STALE" in upper:
        return "DATA_STALE"
    return upper.split(" — ", 1)[0]


def _read_lifecycle(
    path: Path, symbol: str, start_dt: datetime.datetime, end_dt: datetime.datetime,
    move_start: Optional[float], move_end: Optional[float],
) -> Dict[str, Any]:
    """Read executed-trade lifecycle only; never infer fills from signal rows."""
    result: Dict[str, Any] = {"available": False, "path": str(path), "trades": []}
    if not path.exists() or not path.is_file():
        return result
    start_ms, end_ms = int(start_dt.timestamp() * 1000), int(end_dt.timestamp() * 1000)
    try:
        con = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True, timeout=5.0)
        con.row_factory = sqlite3.Row
        rows = con.execute(
            "SELECT * FROM lifecycle_events WHERE event_ts_ms BETWEEN ? AND ? "
            "AND (upper(symbol)=? OR upper(symbol) LIKE ? OR upper(instrument) LIKE ?) "
            "ORDER BY event_ts_ms,event_id",
            (start_ms, end_ms, symbol, symbol + "%", symbol + "%"),
        ).fetchall()
        con.close()
    except (sqlite3.Error, OSError) as exc:
        result["error"] = str(exc)
        return result
    result["available"] = True
    by_trade: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        d = dict(row)
        trade = by_trade.setdefault(d["trade_id"], {
            "trade_id": d["trade_id"], "instrument": d.get("instrument"),
            "instrument_type": d.get("instrument_type"), "side": d.get("side"),
            "entry_price": None, "entry_ts_ms": None, "fill_price": None,
            "fill_ts_ms": None, "exit_price": None, "exit_ts_ms": None,
            "exit_reason": None, "exit_price_source": None,
            "gross_pnl_usd": None, "total_cost_usd": None,
            "net_pnl_usd": None, "r_multiple": None, "events": [],
        })
        trade["events"].append(d["event_type"])
        for key in (
            "instrument", "instrument_type", "side", "entry_price", "entry_ts_ms",
            "fill_price", "fill_ts_ms", "exit_price", "exit_ts_ms", "exit_reason",
            "exit_price_source", "gross_pnl_usd", "total_cost_usd", "net_pnl_usd",
            "r_multiple",
        ):
            if d.get(key) is not None:
                trade[key] = d[key]
    for trade in by_trade.values():
        trade["status"] = "CLOSED" if "CLOSED" in trade["events"] else (
            "OPEN" if "OPENED" in trade["events"] else "REJECTED"
        )
        trade["entry_time"] = _ms_iso(trade["fill_ts_ms"] or trade["entry_ts_ms"])
        trade["exit_time"] = _ms_iso(trade["exit_ts_ms"])
        if (
            move_start and move_end is not None and trade["entry_price"] is not None
            and trade["exit_price"] is not None and move_end != move_start
        ):
            trade["move_capture_pct"] = round(
                abs(trade["exit_price"] - trade["entry_price"]) /
                abs(move_end - move_start) * 100.0, 2
            )
        else:
            trade["move_capture_pct"] = None
        trade["events"] = list(dict.fromkeys(trade["events"]))
    result["trades"] = list(by_trade.values())
    result["executed_count"] = sum(t["status"] in ("OPEN", "CLOSED") for t in by_trade.values())
    return result


def _ms_iso(value: Optional[int]) -> Optional[str]:
    if value is None:
        return None
    return datetime.datetime.fromtimestamp(value / 1000.0, tz=datetime.timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Human-readable output
# ---------------------------------------------------------------------------

_W = 72


def _hr(label: str = "") -> str:
    """Section separator."""
    if label:
        tail = "─" * (_W - len(label) - 4)
        return f"── {label} {tail}"
    return "─" * _W


def _fmt_duration(start_dt: datetime.datetime, end_dt: datetime.datetime) -> str:
    total_s = int((end_dt - start_dt).total_seconds())
    h, rem = divmod(total_s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m}m {s}s"


def _pf(v: Optional[float], fmt: str = ",.6f") -> str:
    """Format an optional float; return '(no data)' when None."""
    return format(v, fmt) if v is not None else "(no data)"


def _print_human(result: Dict[str, Any]) -> None:  # noqa: C901
    BIG = "=" * _W
    win = result["window"]
    pm = result["price_move"]
    execution_pm = result.get("execution_price_move", {})
    usable = win["usable"]
    start_dt = datetime.datetime.fromisoformat(result["start_dt"])
    end_dt = datetime.datetime.fromisoformat(result["end_dt"])

    print(BIG)
    print(f"  MOVE ANALYSIS  {result['symbol']}")
    print(f"  Window  : {result['start_dt']}  ->  {result['end_dt']}")
    print(f"  Journal : {result['journal_path']}")
    print(BIG)

    # Evaluation counts
    print()
    print(_hr("EVALUATION COUNTS"))
    print(f"  Total rows in window (all symbols)  : {win['total_rows_all_symbols']:>9,d}")
    print(f"  Malformed / bad timestamp (skipped) : {win['malformed_skipped']:>9,d}")
    print(f"  Rows for symbol {result['symbol']:<6s}              : {win['total_for_symbol']:>9,d}")
    print(f"  Usable rows                         : {usable:>9,d}")

    print()
    ac = result.get("action_counts", {})
    for k in sorted(ac):
        pct = ac[k] / usable * 100 if usable else 0.0
        print(f"  signal_action={k:<16s}     : {ac[k]:>9,d}  ({pct:.1f}%)")

    print()
    dc = result.get("decision_counts", {})
    for k in sorted(dc):
        pct = dc[k] / usable * 100 if usable else 0.0
        print(f"  decision={k:<22s}    : {dc[k]:>9,d}  ({pct:.1f}%)")

    # Delta execution-truth move
    print()
    print(_hr("DELTA EXECUTION PRICE MOVE"))
    if execution_pm.get("available"):
        abs_m = execution_pm["absolute_move"]
        move_p = execution_pm["move_pct"]
        sign = "+" if (abs_m or 0) >= 0 else ""
        print(f"  First Delta price      : {execution_pm['start_price']:>16,.6f}  at {execution_pm['start_price_ts']}")
        print(f"  Last Delta price       : {execution_pm['end_price']:>16,.6f}  at {execution_pm['end_price_ts']}")
        print(f"  Absolute move          : {sign}{abs_m:>16,.6f}")
        print(f"  Move %                 : {sign}{move_p:>15.4f} %")
        print(f"  Window high            : {execution_pm['high_price']:>16,.6f}  at {execution_pm['high_price_ts']}")
        print(f"  Window low             : {execution_pm['low_price']:>16,.6f}  at {execution_pm['low_price_ts']}")
    else:
        print("  No Delta sidecar rows found for this window.")
        print("  Historical rows recorded before this patch remain Deribit-reference only.")

    # Deribit reference move
    print()
    print(_hr("DERIBIT REFERENCE MOVE  (spot_price)"))
    print(f"  Duration : {_fmt_duration(start_dt, end_dt)}")
    if pm.get("start_price") is not None and pm.get("end_price") is not None:
        abs_m = pm["absolute_move"]
        move_p = pm["move_pct"]
        sign = "+" if (abs_m or 0) >= 0 else ""
        print(f"  First valid spot_price : {pm['start_price']:>16,.6f}  at {pm['start_price_ts']}")
        print(f"  Last  valid spot_price : {pm['end_price']:>16,.6f}  at {pm['end_price_ts']}")
        print(f"  Absolute move          : {sign}{abs_m:>16,.6f}")
        print(f"  Move %                 : {sign}{move_p:>15.4f} %")
    else:
        print("  No valid spot_price found in window (all zero or missing).")
    print("  [Observation only -- no causal claim is made.]")

    if pm.get("high_price") is not None:
        print(f"  Window high            : {pm['high_price']:>16,.6f}  at {pm['high_price_ts']}")
        print(f"  Window low             : {pm['low_price']:>16,.6f}  at {pm['low_price_ts']}")

    # Executed trades come only from the lifecycle SQLite, never inferred.
    print()
    print(_hr("SYSTEM ACTION / TRADE LIFECYCLE"))
    lifecycle = result.get("lifecycle", {})
    trades = [t for t in lifecycle.get("trades", []) if t.get("status") in ("OPEN", "CLOSED")]
    if trades:
        print(f"  SYSTEM ACTION: {len(trades)} EXECUTED TRADE(S) RECORDED")
        for t in trades:
            print(f"  Trade ID : {t['trade_id']}  {t.get('instrument') or ''}  {t.get('side') or ''}")
            print(f"    Entry   : {_pf(t.get('fill_price') or t.get('entry_price'), ',.6f')} at {t.get('entry_time') or '(missing)'}")
            print(f"    Exit    : {_pf(t.get('exit_price'), ',.6f')} at {t.get('exit_time') or '(open/missing)'}")
            print(f"    PnL     : {_pf(t.get('net_pnl_usd'), ',.2f')} USD  R={_pf(t.get('r_multiple'), '.2f')}")
            print(f"    Reason  : {t.get('exit_reason') or t.get('status')}  source={t.get('exit_price_source') or '(missing)'}")
            print(f"    Capture : {_pf(t.get('move_capture_pct'), '.2f')}% of window endpoint move")
    else:
        print("  SYSTEM ACTION: NO TRADE RECORDED")
        print("  Actual Entry/Exit: N/A (no executed lifecycle row; not fabricated)")
        if pm.get("start_price") is not None and pm.get("end_price") is not None:
            print(f"  Reference move start : {pm['start_price']:,.6f} at {pm['start_price_ts']}")
            print(f"  Reference move end   : {pm['end_price']:,.6f} at {pm['end_price_ts']}")
        if not lifecycle.get("available"):
            print(f"  Lifecycle DB unavailable: {lifecycle.get('path')}")

        norm = result.get("normalised_reason_frequency", [])
        for item in norm[:10]:
            pct = item["count"] / usable * 100 if usable else 0.0
            print(f"  {item['reason']:<32s}: {item['count']:>7,d} ({pct:5.1f}%)")
        max_score = result["scores"]["final_score"].get("max")
        print(
            f"  Maximum score: {_pf(max_score, '.2f')} at "
            f"{result.get('max_final_score_ts') or '(missing)'}  Required score: {_SCORE_THRESHOLD:.0f}"
        )

    # Reason frequency
    print()
    print(_hr("REASON FREQUENCY"))
    rf = result.get("reason_frequency", [])
    if rf:
        for item in rf[:15]:
            reason = item["reason"]
            count = item["count"]
            pct = count / usable * 100 if usable else 0.0
            print(f"  {reason:<55s}: {count:>7,d}  ({pct:5.1f}%)")
        if len(rf) > 15:
            print(f"  ... and {len(rf) - 15} more distinct reasons "
                  "(use --json-output for full list)")
    else:
        print("  No reason data found.")

    # Score summary
    print()
    print(_hr("SCORE SUMMARY"))
    for col in _SCORE_COLS:
        s = result["scores"][col]
        print(
            f"  {col:<15s}  n={s['n']:>8,d}  "
            f"min={_pf(s['min'], '.4f'):<12s}  "
            f"max={_pf(s['max'], '.4f'):<12s}  "
            f"avg={_pf(s['avg'], '.4f')}"
        )
    print(
        f"  Threshold crossings (final_score >= {_SCORE_THRESHOLD:.0f}) "
        f": {result['threshold_crossings_gte_80']:>7,d}"
    )

    # Component scores
    print()
    print(_hr("COMPONENT SCORES"))
    for col in _COMPONENT_COLS:
        s = result["components"][col]
        label = col.replace("component_", "")
        print(
            f"  {label:<22s}  n={s['n']:>8,d}  "
            f"min={_pf(s['min'], '.4f'):<12s}  "
            f"max={_pf(s['max'], '.4f'):<12s}  "
            f"avg={_pf(s['avg'], '.4f')}"
        )

    # Source status
    print()
    print(_hr("SOURCE STATUS FREQUENCY"))
    for col in _SOURCE_COLS:
        label = col.replace("source_", "")
        counts = result["source_status"][col]
        if counts:
            parts = "  ".join(f"{k}={v:,}" for k, v in sorted(counts.items()))
            print(f"  {label:<22s}: {parts}")
        else:
            print(f"  {label:<22s}: (no data)")

    # Validity flags and data quality
    print()
    print(_hr("VALIDITY FLAGS  &  DATA QUALITY"))
    for col in _BOOL_COLS:
        cts = result["validity_flags"][col]
        pct_true = cts["True"] / usable * 100 if usable else 0.0
        print(
            f"  {col:<15s}: True={cts['True']:,}  ({pct_true:.1f}%)  "
            f"False={cts['False']:,}  missing={cts['missing']:,}"
        )
    dq = result["data_quality"]
    if dq["n"] > 0:
        print(
            f"  data_quality   : n={dq['n']:,}  min={dq['min']}  "
            f"max={dq['max']}  avg={dq['avg']}"
        )
    else:
        print("  data_quality   : (no data in window)")
    xe = result["cross_exchange"]
    print(f"  confirmation > 0 : {xe['confirmation_gt0']:,}")
    print(f"  conflict > 0     : {xe['conflict_gt0']:,}")

    # Bias / regime
    print()
    print(_hr("BIAS  /  REGIME DISTRIBUTION"))
    for k, v in sorted(result.get("bias_counts", {}).items()):
        pct = v / usable * 100 if usable else 0.0
        print(f"  bias={k:<12s}: {v:,}  ({pct:.1f}%)")
    for k, v in sorted(result.get("regime_counts", {}).items()):
        pct = v / usable * 100 if usable else 0.0
        print(f"  regime={k:<12s}: {v:,}  ({pct:.1f}%)")
    for k, v in sorted(result.get("gex_regime_counts", {}).items()):
        pct = v / usable * 100 if usable else 0.0
        print(f"  gex_regime={k:<12s}: {v:,}  ({pct:.1f}%)")

    # Gap detection
    print()
    print(_hr("MISSING INTERVAL DETECTION"))
    gaps = result.get("gaps", [])
    print(f"  Gap threshold (per-symbol) : {result['gap_threshold_s']} s")
    print(f"  Gaps detected              : {len(gaps):,}")
    if gaps:
        for g in gaps[:10]:
            print(f"    {g['from']}  ->  {g['to']}  ({g['duration_s']:.1f} s)")
        if len(gaps) > 10:
            print(f"    ... and {len(gaps) - 10} more gaps (use --json-output for full list)")

    print()
    print(BIG)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="analyze_move",
        description=(
            "Read-only move analysis tool for the V3.3 PAPER Decision Journal. "
            "Streams the CSV row-by-row; never modifies any file."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Timestamps must be ISO 8601 with an explicit UTC offset, e.g.\n"
            "  2026-09-04T04:00:00+00:00\n"
            "  2026-09-04T04:00:00Z\n\n"
            "Naive (no offset) timestamps are rejected."
        ),
    )
    p.add_argument(
        "--journal",
        type=Path,
        default=_DEFAULT_JOURNAL,
        metavar="PATH",
        help=f"Path to signals CSV. Default: <repo>/datasets/PHASE10_GEX_PAPER_SIGNALS.csv",
    )
    p.add_argument(
        "--lifecycle-db", type=Path, default=_DEFAULT_LIFECYCLE, metavar="PATH",
        help="Read-only executed-trade lifecycle SQLite path.",
    )
    p.add_argument(
        "--price-reference-journal", type=Path,
        default=_DEFAULT_PRICE_REFERENCE, metavar="PATH",
        help="Delta execution/Deribit reference sidecar CSV path.",
    )
    p.add_argument(
        "--symbol",
        required=True,
        metavar="SYM",
        help="Asset symbol to analyse (case-insensitive), e.g. BTC or ETH.",
    )
    p.add_argument(
        "--start",
        required=True,
        metavar="TS",
        help="Window start -- ISO 8601 with explicit UTC offset.",
    )
    p.add_argument(
        "--end",
        required=True,
        metavar="TS",
        help="Window end -- ISO 8601 with explicit UTC offset.",
    )
    p.add_argument(
        "--json-output",
        action="store_true",
        default=False,
        help="Emit a JSON object to stdout instead of the human-readable report.",
    )
    p.add_argument(
        "--gap-threshold-seconds",
        type=float,
        default=10.0,
        metavar="SECS",
        help=(
            "Per-symbol interval gap threshold in seconds. "
            "Consecutive rows separated by more than this value are reported "
            "as missing intervals. Default: 10."
        ),
    )
    return p


def main() -> None:
    parser = _build_arg_parser()
    args = parser.parse_args()

    # -- journal path ---------------------------------------------------------
    journal_path: Path = args.journal
    if not journal_path.is_absolute():
        journal_path = Path.cwd() / journal_path
    journal_path = journal_path.resolve()

    if not journal_path.exists():
        _die(f"Journal file not found: {journal_path}")
    if not journal_path.is_file():
        _die(f"Journal path is not a regular file: {journal_path}")

    # -- timestamps -----------------------------------------------------------
    try:
        start_dt = _parse_utc_timestamp(args.start, "--start")
    except ValueError as exc:
        _die(str(exc))

    try:
        end_dt = _parse_utc_timestamp(args.end, "--end")
    except ValueError as exc:
        _die(str(exc))

    if start_dt >= end_dt:
        _die(
            f"--start must be strictly before --end.\n"
            f"  --start : {start_dt.isoformat()}\n"
            f"  --end   : {end_dt.isoformat()}"
        )

    # -- gap threshold --------------------------------------------------------
    gap_threshold_s: float = args.gap_threshold_seconds
    if gap_threshold_s <= 0.0:
        _die(f"--gap-threshold-seconds must be > 0. Got: {gap_threshold_s}")

    # -- symbol ---------------------------------------------------------------
    symbol = args.symbol.strip()
    if not symbol:
        _die("--symbol must be a non-empty string.")

    # -- run ------------------------------------------------------------------
    result = analyze(
        journal_path=journal_path,
        symbol=symbol,
        start_dt=start_dt,
        end_dt=end_dt,
        gap_threshold_s=gap_threshold_s,
        lifecycle_path=args.lifecycle_db,
        price_reference_path=args.price_reference_journal,
    )

    # -- guard: no usable rows ------------------------------------------------
    if result["window"]["usable"] == 0:
        total_all = result["window"]["total_rows_all_symbols"]
        if total_all == 0:
            _die(
                f"No rows found in window "
                f"[{start_dt.isoformat()}, {end_dt.isoformat()}]."
            )
        else:
            _die(
                f"No usable rows for symbol {symbol!r} in window "
                f"[{start_dt.isoformat()}, {end_dt.isoformat()}]. "
                f"({total_all:,} rows found for other symbols in this window.)"
            )

    # -- output ---------------------------------------------------------------
    if args.json_output:
        print(json.dumps(result, indent=2, default=str))
    else:
        _print_human(result)


if __name__ == "__main__":
    main()
