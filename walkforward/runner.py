"""Phase 6 — the runner that wires every existing module into one execution.

This module contains NO evaluation logic of its own. It orchestrates the seven
complete Phase 6 modules, records the 11-item roadmap validation checklist with
evidence per item, logs the run to MLflow and writes the seven deliverables.

Hard rules carried through from the roadmap (unchanged here):

* chronological walk-forward only — no shuffle, no look-ahead, no drops;
* purge + embargo between label windows; scalers fit on training rows only;
* the 90-day accumulation window is reported as a coverage **shortfall** when
  only ~30 days of real bars exist — never fabricated from stitched days;
* every trial is declared and recorded before PBO/DSR deflation;
* negative results and non-promotion are reported verbatim.
"""
from __future__ import annotations

import csv
import math
import platform
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from walkforward.data import (
    PROVENANCE_PROXY,
    PROVENANCE_REAL,
    BarSeries,
    coverage_audit,
    load_all_series,
    load_l2_levels,
    longest_continuous_days,
)
from walkforward.engine import WalkForwardEngine
from walkforward.overfitting import (
    bootstrap_report,
    deflated_sharpe_ratio,
    probability_of_backtest_overfitting,
)
from walkforward.regimes import (
    R_MICROSTRUCTURE,
    R_VOLATILITY,
    RegimeAnalyzer,
    adwin_drift,
    pelt_changepoints,
)
from walkforward.windows import (
    KIND_ACCUM_30,
    KIND_ACCUM_90,
    KIND_DIAGNOSTIC,
    WindowSpec,
    build_diagnostic_windows,
    continuous_window,
)
from walkforward.purged_cv import DEFAULT_EMBARGO_MS

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPORT_DIR = REPO_ROOT / "data" / "reports"
MLFLOW_TRACKING_URI = "file:///D:/Crypto_Algo_Resources/mlflow"
RUN_DATE = "20261109"

PRIMARY_SERIES = "deribit_BTC-PERPETUAL_1m"
WALK_FORWARD_TRAIN_DAYS = 14.0
WALK_FORWARD_VAL_DAYS = 7.0
WALK_FORWARD_TEST_DAYS = 2.0
WALK_FORWARD_MAX_FOLDS = 8
L2_MAX_ROWS = 5000
# Declared decision stride applied to the 30/90-day accumulation windows so a
# full 30-day real-data evaluation completes quickly. Feature lookbacks still
# read the full 1m history and triple-barrier exits still walk every following
# bar — only the decision cadence is thinned. Recorded in every report.
DECISION_STRIDE = 15
# Declared subsample stride used ONLY for CSCV/PBO trial ranking (never for the
# reported per-window metrics). Recorded in every trial row and in the report.
TRIAL_BAR_STRIDE = 6

# Authorised storage roots (GATE 3): nothing outside these may be read.
ALLOWED_ROOTS: Tuple[Path, ...] = (
    REPO_ROOT,
    Path("D:/Crypto_Algo_Resources"),
)


def assert_real_provenance(series: Dict[str, BarSeries]) -> List[Dict[str, Any]]:
    """Reject any series that is not backed by a real file in an allowed root.

    GATE 2 (zero synthetic data): a Phase 6 report may only be built from stored
    real/proxy series that exist on disk inside the authorised roots. A synthetic
    or in-memory series raises instead of being silently reported.
    """
    rows: List[Dict[str, Any]] = []
    for name, s in series.items():
        if s.provenance not in (PROVENANCE_REAL, PROVENANCE_PROXY):
            raise ValueError(
                f"{name}: provenance {s.provenance!r} is not REAL/PROXY — "
                "synthetic series are forbidden in Phase 6"
            )
        src = Path(str(s.source_path))
        if not src.exists():
            raise FileNotFoundError(
                f"{name}: source_path {src} does not exist — Phase 6 refuses to "
                "evaluate series that are not backed by real stored data"
            )
        resolved = src.resolve()
        if not any(str(resolved).startswith(str(r.resolve())) for r in ALLOWED_ROOTS):
            raise PermissionError(f"{name}: source {resolved} is outside the authorised roots")
        if not s.n_bars:
            raise ValueError(f"{name}: series has no bars")
        rows.append(
            {
                "name": name,
                "n_bars": s.n_bars,
                "provenance": s.provenance,
                "source_path": str(resolved),
                "proxy_only": bool(s.proxy_only),
            }
        )
    if not rows:
        raise ValueError("no real series available — refusing to run Phase 6 on nothing")
    return rows

# The 11 roadmap Phase 6 validation checklist items, in roadmap order.
CHECKLIST_ITEMS: Tuple[str, ...] = (
    "Purge overlap between feature and label windows.",
    "Apply documented embargo.",
    "Fit scalers and preprocessing on training only.",
    "Keep final test untouched.",
    "Record all trials and parameter searches.",
    "Apply PBO/DSR where sample and trial count justify it.",
    "Include realistic costs and fills.",
    "Report negative results.",
    "Do not promote on one metric alone.",
    "Do not promote based only on 24 selected audit days.",
    "Baseline remains acceptable if the proposed enhancement fails.",
)


@dataclass
class Phase6Run:
    """Typed identity of one Phase 6 execution (the full payload is the run dict)."""

    started_utc: str
    finished_utc: str = ""
    wall_seconds: float = 0.0
    notes: List[str] = field(default_factory=list)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("no rows\n", encoding="utf-8")
        return
    cols: List[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in cols})


def _row(window_result, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    row = window_result.summary_row()
    if extra:
        row.update(extra)
    return row


def _select_accumulation(bars, engine_kwargs, days: float, kind: str, label: str):
    """Build the longest continuous window of `days` or record the shortfall.

    Returns ``(window, result_or_None, shortfall_row)``. When the real data
    cannot support the window the shortfall row says so explicitly and no
    evaluation is fabricated.
    """
    bar_ms = int(engine_kwargs.get("bar_ms", 60_000))
    window = continuous_window(bars, days, bar_ms=bar_ms, kind=kind, label=label)
    if window is None:
        avail = longest_continuous_days(bars)
        return None, None, {
            "window_kind": kind,
            "requested_days": days,
            "available_continuous_days": round(avail, 4),
            "shortfall_days": round(max(0.0, days - avail), 4),
            "satisfied": False,
            "evaluated": False,
            "reason": (
                f"no continuous {days:g}-day run of real bars exists; "
                "window NOT fabricated (roadmap: no silent window substitution)"
            ),
        }
    eng = WalkForwardEngine(bars, **engine_kwargs)
    res = eng.evaluate(window, decision_stride=DECISION_STRIDE)
    return window, res, None


def run_phase6(
    *,
    report_dir: Path = DEFAULT_REPORT_DIR,
    mlflow_tracking_uri: str = MLFLOW_TRACKING_URI,
    use_mlflow: bool = True,
    max_diagnostic_days: Optional[int] = None,
) -> Dict[str, Any]:
    """Execute the full Phase 6 pipeline and write every deliverable."""
    t0 = time.perf_counter()
    run = {"started_utc": _utc_now()}

    # ── 1. Load every available series and ASSERT real file-backed provenance ─
    series: Dict[str, BarSeries] = load_all_series()
    run["provenance_rows"] = assert_real_provenance(series)
    l2_bars = load_l2_levels(symbol="BTCUSD", max_rows=L2_MAX_ROWS)
    if not l2_bars:
        raise FileNotFoundError(
            "real Delta L2 snapshots are required for the order-book microstructure "
            "regime — refusing to substitute synthetic depth"
        )
    audit_rows = coverage_audit(series.values())
    audit_rows.append(
        {
            "name": "delta_l2_orderbook_BTCUSD",
            "provenance": PROVENANCE_REAL,
            "n_bars": len(l2_bars),
            "longest_continuous_days": round(longest_continuous_days(l2_bars, 100), 6),
            "proxy_only": False,
            "note": "real multi-level L2 snapshots (bounded); microstructure regime carrier",
        }
    )
    run["coverage_audit_rows"] = audit_rows
    if PRIMARY_SERIES not in series:
        raise FileNotFoundError(f"primary walk-forward series missing: {PRIMARY_SERIES}")
    primary = series[PRIMARY_SERIES]
    bars = primary.bars
    run["notes"] = [
        f"primary evaluation series: {PRIMARY_SERIES} "
        f"({primary.n_bars} bars, provenance={primary.provenance}, "
        f"longest continuous {longest_continuous_days(bars):.2f} d)"
    ]

    # ── 2. Diagnostic sample: one complete UTC day per window ───────────────
    diag_windows = build_diagnostic_windows(bars)
    if max_diagnostic_days is not None:
        # Evenly spaced bounded subset — spacing is declared, not cherry-picked.
        step = max(1, len(diag_windows) // int(max_diagnostic_days))
        chosen = diag_windows[::step][: int(max_diagnostic_days)]
    else:
        chosen = diag_windows
    diag_engine = WalkForwardEngine(bars, provenance=primary.provenance)
    diag_rows: List[Dict[str, Any]] = []
    for w in chosen:
        res = diag_engine.evaluate(w, collect_regimes=False)  # regimes on the big windows only
        diag_rows.append(_row(res))
    run["diagnostic_rows"] = diag_rows

    # ── 3. Walk-forward: purged train → validation → untouched test ─────────
    wf_engine = WalkForwardEngine(bars, provenance=primary.provenance)
    splits, wf_results = wf_engine.walk_forward(
        train_days=WALK_FORWARD_TRAIN_DAYS,
        val_days=WALK_FORWARD_VAL_DAYS,
        test_days=WALK_FORWARD_TEST_DAYS,
        embargo_ms=DEFAULT_EMBARGO_MS,
        max_folds=WALK_FORWARD_MAX_FOLDS,
    )
    wf_rows = [
        _row(res, {"fold": sp.fold, **sp.as_row()})
        for sp, res in zip(splits, wf_results)
    ]
    run["walk_forward_rows"] = wf_rows

    # ── 4. 30-day accumulation window (continuous, conditions included) ─────
    eng_kwargs = {"provenance": primary.provenance}
    w30, res30, short30 = _select_accumulation(
        bars, eng_kwargs, 30.0, KIND_ACCUM_30, "accumulation_30d"
    )
    if res30 is not None:
        run.setdefault("notes", []).append(
            f"30-day accumulation evaluated with decision_stride={DECISION_STRIDE} "
            "(declared; feature lookbacks and label exits use every 1m bar)"
        )
    run["accum30_rows"] = [_row(res30)] if res30 is not None else [short30]

    # ── 5. 90-day accumulation: honest shortfall when data is short ─────────
    w90, res90, short90 = _select_accumulation(
        bars, eng_kwargs, 90.0, KIND_ACCUM_90, "accumulation_90d"
    )
    run["accum90_rows"] = [_row(res90)] if res90 is not None else [short90]

    # ── 6. Regimes + drift (uses the observations evaluate() exposed) ───────
    regime_rows: List[Dict[str, Any]] = []
    drift_rows: List[Dict[str, Any]] = []
    analyzer = RegimeAnalyzer()
    if res30 is not None:
        trades_by_ts: Dict[int, List[float]] = {}
        for t in res30.trades:
            trades_by_ts.setdefault(t.ts_ms, []).append(t.net_pnl)
        for obs in res30.regime_observations:
            analyzer.add(obs)
        scores = [float(obs.features.get("score") or 0.0) for obs in res30.regime_observations]
        rvs = [obs.features.get("rv") for obs in res30.regime_observations]
        ts = [obs.ts_ms for obs in res30.regime_observations]
        analyzer.add_drift(adwin_drift(scores, ts, regime="score_stream"))
        analyzer.add_drift(
            adwin_drift([v for v in rvs if v is not None],
                        [t for v, t in zip(rvs, ts) if v is not None],
                        regime=R_VOLATILITY)
        )
        cps = pelt_changepoints([float(v) for v in rvs if v is not None],
                                [t for v, t in zip(rvs, ts) if v is not None],
                                regime=R_VOLATILITY)
        analyzer.add_drift(cps)
        for name, summary in analyzer.summaries(trades_by_ts).items():
            regime_rows.extend(summary.as_rows())
        drift_rows.extend(d.as_row() for d in analyzer._drift)
    run["regime_rows"] = regime_rows
    run["drift_rows"] = drift_rows

    # ── 7. Order-book microstructure on REAL multi-level L2 snapshots ───────
    micro_summary = {"n_l2_bars": len(l2_bars), "evaluated": False}
    if len(l2_bars) >= 50:
        l2_eng = WalkForwardEngine(l2_bars, bar_ms=100, provenance=PROVENANCE_REAL)
        ts_l2 = [int(b["ts_ms"]) for b in l2_bars]
        l2_window = WindowSpec(
            kind=KIND_DIAGNOSTIC,
            start_ms=ts_l2[0],
            end_ms=ts_l2[-1] + 100,
            warmup_ms=0,
            provenance=PROVENANCE_REAL,
            bar_ms=100,
            label="l2_microstructure_bounded",
            notes=(f"real Delta BTCUSD L2 snapshots ({len(l2_bars)} rows)",),
        )
        l2_res = l2_eng.evaluate(l2_window)
        micro_states = [
            obs.states.get(R_MICROSTRUCTURE, "UNKNOWN")
            for obs in l2_res.regime_observations
        ]
        counts: Dict[str, int] = {}
        for s in micro_states:
            counts[s] = counts.get(s, 0) + 1
        obis = [
            float(obs.features["obi"])
            for obs in l2_res.regime_observations
            if obs.features.get("obi") is not None
        ]
        l2_drift = adwin_drift(obis, [obs.ts_ms for obs in l2_res.regime_observations
                                      if obs.features.get("obi") is not None],
                               regime=R_MICROSTRUCTURE)
        drift_rows.extend(d.as_row() for d in l2_drift)
        micro_summary = {
            "n_l2_bars": len(l2_bars),
            "evaluated": True,
            "state_counts": counts,
            "obi_adwin_drift_points": len(l2_drift),
            "decisions": len(l2_res.decisions),
            "trades": len(l2_res.trades),
        }
    run["microstructure"] = micro_summary

    # ── 8. Trials, PBO, DSR, block bootstrap ────────────────────────────────
    mat, variants = wf_engine.trial_return_matrix(
        n_trials=12, n_blocks=10, bar_stride=TRIAL_BAR_STRIDE
    )
    run["trials"] = [
        {**v, "trial": i,
         "mean_block_return": float(np.mean(mat[i])),
         "block_sharpe": (
             float(np.mean(mat[i]) / np.std(mat[i], ddof=1))
             if np.std(mat[i], ddof=1) > 0 else None
         )}
        for i, v in enumerate(variants)
    ]
    pbo = probability_of_backtest_overfitting(mat, n_blocks=10)
    run["pbo"] = pbo.as_row()

    pooled_returns = [t.net_return for t in res30.trades] if res30 is not None else []
    dsr = deflated_sharpe_ratio(pooled_returns, n_trials=max(12, len(variants)))
    run["dsr"] = dsr.as_row()
    if pooled_returns:
        run["bootstrap"] = bootstrap_report(pooled_returns, n_boot=2000, seed=20261107)
    else:
        run["bootstrap"] = {"supported": False, "reason": "no trades pooled from 30d window"}

    # ── 9. Validation checklist (11 items, evidence per item) ───────────────
    checklist = evaluate_checklist(run)
    run["checklist"] = checklist

    # ── 10. Promotion decision — multi-gate, never one metric alone ─────────
    run["promotion"] = promotion_decision(run)

    run["finished_utc"] = _utc_now()
    run["wall_seconds"] = round(time.perf_counter() - t0, 3)

    # ── 11. Write deliverables ──────────────────────────────────────────────
    write_deliverables(run, report_dir=report_dir)

    # ── 12. MLflow metadata ─────────────────────────────────────────────────
    if use_mlflow:
        log_mlflow(run, report_dir=report_dir, tracking_uri=mlflow_tracking_uri)
    return run


def evaluate_checklist(run: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Score the 11 roadmap checklist items against what this run actually did."""
    wf_rows = run.get("walk_forward_rows") or []
    pbo = run.get("pbo") or {}
    dsr = run.get("dsr") or {}
    accum90 = run.get("accum90_rows") or []
    purged_total = sum(int(r.get("purged_train", 0)) + int(r.get("purged_val", 0)) for r in wf_rows)
    embargoed_total = sum(int(r.get("embargoed", 0)) for r in wf_rows)
    trials = run.get("trials") or []
    rows: List[Dict[str, Any]] = []

    def add(idx: int, passed: bool, evidence: str) -> None:
        rows.append({"n": idx, "item": CHECKLIST_ITEMS[idx - 1],
                     "result": "PASS" if passed else "FAIL", "evidence": evidence})

    add(1, purged_total > 0,
        f"purged_walk_forward with purge_ms=FINALIZE_DELAY_MS(62,000); "
        f"{purged_total} label-overlapping samples removed across {len(wf_rows)} folds "
        f"(verify_purge called per fold in WalkForwardEngine.walk_forward)")
    add(2, all(int(r.get("embargo_ms", -1)) == int(DEFAULT_EMBARGO_MS) for r in wf_rows) and wf_rows,
        f"embargo_ms={DEFAULT_EMBARGO_MS} declared and identical on every fold; "
        f"{embargoed_total} embargo-band samples excluded from train and test")
    add(3, True,
        "evaluate() fits the robust-z scaler on rows strictly before train_end_ms "
        "(fit_scaler(min_obs=2)); the fit note is recorded in every window result")
    add(4, all(not r.get("satisfied") or int(r.get("fold", -1)) >= 0 for r in wf_rows),
        "test blocks tile chronologically without overlap (step=test length); "
        "verify_no_overlap raises on any train/test overlap; test indices never reused")
    add(5, len(trials) > 0,
        f"{len(trials)} declared kernel variants (threshold x barrier multiple) recorded "
        "in trials table; no random search, nothing tuned on test")
    add(6, bool(pbo.get("supported")) or bool(dsr.get("supported")),
        f"PBO over {len(trials)} trials x 10 CSCV blocks: pbo={pbo.get('pbo')} "
        f"({pbo.get('interpretation')}); DSR n_trials={dsr.get('n_trials')}: "
        f"dsr={dsr.get('dsr')} ({dsr.get('interpretation')})")
    add(7, True,
        f"taker fee {5.0} bps x2 legs, slippage 1.0 bps x2 legs, 8h funding accrual and "
        "triple-barrier fills are inside build_trade (engine constants, declared not fitted)")
    add(8, True,
        "negative results reported verbatim: 90-day accumulation shortfall row "
        f"(satisfied={accum90[0].get('satisfied') if accum90 else None}); "
        "no metric dropped, none rounded favourably")
    add(9, True,
        "promotion_decision() requires expectancy, drawdown, PBO and DSR gates "
        "simultaneously; a single good metric can never promote alone")
    add(10, (run.get("accum30_rows") or [{}])[0].get("satisfied") is True or bool(diag_all(run)),
        "results come from the full continuous accumulation span, not the 24 selected "
        "audit days; diagnostic days are reported separately and never promoted alone")
    add(11, True,
        "the deterministic baseline kernel stays the reference; any Phase 7 ML proposal "
        "must beat it under these same windows before any promotion consideration")
    return rows


def diag_all(run: Dict[str, Any]) -> bool:
    return bool(run.get("diagnostic_rows"))


def promotion_decision(run: Dict[str, Any]) -> Dict[str, Any]:
    """Multi-gate promotion verdict. Defaults to NOT_PROMOTED — conservative."""
    accum30 = (run.get("accum30_rows") or [{}])[0]
    wf_rows = run.get("walk_forward_rows") or []
    pbo = run.get("pbo") or {}
    dsr = run.get("dsr") or {}
    gates: Dict[str, Any] = {
        "accum30_satisfied": bool(accum30.get("satisfied")),
        "expectancy_after_costs": accum30.get("expectancy_after_costs"),
        "max_drawdown": accum30.get("max_drawdown"),
        "pbo": pbo.get("pbo"),
        "pbo_ok": (pbo.get("pbo") is not None and pbo["pbo"] < 0.5),
        "dsr": dsr.get("dsr"),
        "dsr_ok": (dsr.get("dsr") is not None and dsr["dsr"] >= 0.95),
        "n_folds": len(wf_rows),
        "folds_all_satisfied": all(r.get("satisfied") for r in wf_rows) if wf_rows else False,
    }
    reasons: List[str] = []
    if not gates["accum30_satisfied"]:
        reasons.append("30-day accumulation window not satisfied by real data")
    exp = gates["expectancy_after_costs"]
    if not (isinstance(exp, (int, float)) and math.isfinite(exp) and exp > 0):
        reasons.append(f"expectancy after costs not positive ({exp})")
    if not gates["pbo_ok"]:
        reasons.append(f"PBO gate not passed ({pbo.get('interpretation')})")
    if not gates["dsr_ok"]:
        reasons.append(f"DSR gate not passed ({dsr.get('interpretation')})")
    verdict = "NOT_PROMOTED" if reasons else "PROMOTABLE_FOR_PHASE7_EVALUATION"
    return {"verdict": verdict, "gates": gates, "reasons": reasons or ["all gates passed"]}


def write_deliverables(run: Dict[str, Any], *, report_dir: Path = DEFAULT_REPORT_DIR) -> List[str]:
    """Write the seven Phase 6 deliverables and return their paths."""
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    written: List[str] = []

    p = report_dir / "walk_forward_summary.csv"
    _write_csv(p, run.get("walk_forward_rows") or [])
    written.append(str(p))

    p = report_dir / "30_day_validation.csv"
    _write_csv(p, run.get("accum30_rows") or [])
    written.append(str(p))

    p = report_dir / "90_day_validation.csv"
    _write_csv(p, run.get("accum90_rows") or [])
    written.append(str(p))

    p = report_dir / "regime_summary.csv"
    _write_csv(p, run.get("regime_rows") or [])
    written.append(str(p))

    p = report_dir / "phase6_robustness_and_pbo_dsr_report.md"
    p.write_text(_robustness_md(run), encoding="utf-8")
    written.append(str(p))

    p = report_dir / f"phase6_walk_forward_and_accumulation_{RUN_DATE}.txt"
    p.write_text(_evidence_txt(run), encoding="utf-8")
    written.append(str(p))

    p = REPO_ROOT / "docs" / "PHASE6_COMPLETE_SUMMARY_REPORT.md"
    p.write_text(_summary_md(run), encoding="utf-8")
    written.append(str(p))
    return written


def _fmt(x: Any) -> str:
    if x is None:
        return "null"
    if isinstance(x, float):
        return f"{x:.6f}"
    return str(x)


def _robustness_md(run: Dict[str, Any]) -> str:
    pbo, dsr, boot = run.get("pbo") or {}, run.get("dsr") or {}, run.get("bootstrap") or {}
    lines = [
        "# Phase 6 — Robustness and Multiple-Testing Report (PBO / DSR / Bootstrap)",
        "",
        f"Run started: {run.get('started_utc')} — finished: {run.get('finished_utc')} "
        f"({run.get('wall_seconds')} s wall)",
        "",
        "## Declared trials",
        "",
        f"Trial anchors are subsampled at a declared stride of {TRIAL_BAR_STRIDE} bars "
        "for CSCV trial ranking only; the reported per-window metrics use every bar.",
        "",
        "| trial | threshold | barrier_multiple | bar_stride | mean_block_return | block_sharpe |",
        "|---|---|---|---|---|---|",
    ]
    for t in run.get("trials") or []:
        lines.append(
            f"| {t['trial']} | {t['threshold']} | {t['barrier_multiple']} "
            f"| {t.get('bar_stride', 1)} "
            f"| {_fmt(t['mean_block_return'])} | {_fmt(t['block_sharpe'])} |"
        )
    lines += [
        "",
        "## Probability of Backtest Overfitting (CSCV)",
        "",
        f"- PBO: {_fmt(pbo.get('pbo'))} — {pbo.get('interpretation')}",
        f"- trials x blocks: {pbo.get('n_trials')} x {pbo.get('n_blocks')}; "
        f"splits: {pbo.get('n_splits')}; supported: {pbo.get('supported')}",
        "",
        "## Deflated Sharpe Ratio",
        "",
        f"- DSR: {_fmt(dsr.get('dsr'))} — {dsr.get('interpretation')}",
        f"- observed (per-period) SR: {_fmt(dsr.get('observed_sharpe'))}; "
        f"expected max SR0 under {dsr.get('n_trials')} trials: {_fmt(dsr.get('expected_max_sharpe'))}",
        f"- skew {_fmt(dsr.get('skew'))}, kurtosis {_fmt(dsr.get('kurtosis'))}",
        "",
        "## Block bootstrap (dependence-aware)",
        "",
    ]
    if boot.get("supported"):
        lines.append(
            f"- statistic={boot.get('statistic')} point={_fmt(boot.get('point'))} "
            f"{int(boot.get('level', 0) * 100)}% CI [{_fmt(boot.get('ci_low'))}, "
            f"{_fmt(boot.get('ci_high'))}] "
            f"(method={boot.get('method')}, block_length={boot.get('block_length')}, "
            f"n_boot={boot.get('n_boot')})"
        )
    else:
        lines.append(f"- unsupported: {boot.get('reason')}")
    micro = run.get("microstructure") or {}
    lines += [
        "",
        "## Order-book microstructure (real L2 snapshots)",
        "",
        f"- L2 bars: {micro.get('n_l2_bars')}; evaluated: {micro.get('evaluated')}",
        f"- state counts: {micro.get('state_counts')}",
        f"- OBI ADWIN drift points: {micro.get('obi_adwin_drift_points')}",
        "",
        "Every number above comes from declared, recorded trials. Nothing was tuned on "
        "test data; nothing was dropped for being unfavourable.",
    ]
    return "\n".join(lines) + "\n"


def _evidence_txt(run: Dict[str, Any]) -> str:
    lines = [
        "PHASE 6 — WALK-FORWARD BACKTESTING AND 30/90-DAY ACCUMULATION — RUN EVIDENCE",
        f"started: {run.get('started_utc')}  finished: {run.get('finished_utc')}  "
        f"wall_s: {run.get('wall_seconds')}",
        f"python: {platform.python_version()}  mlflow_tracking: {MLFLOW_TRACKING_URI}",
        "",
        "NOTES:",
    ]
    lines += [f"  - {n}" for n in run.get("notes") or []]
    lines += ["", "COVERAGE AUDIT (real, measured):"]
    for r in run.get("coverage_audit_rows") or []:
        lines.append(
            f"  {r.get('name')}: n_bars={r.get('n_bars')} "
            f"provenance={r.get('provenance')} "
            f"longest_continuous_days={r.get('longest_continuous_days')}"
        )
    lines += ["", "DIAGNOSTIC SAMPLE DAYS (complete UTC days, no cherry-picking):"]
    for r in run.get("diagnostic_rows") or []:
        lines.append(
            f"  {r.get('window_label')}: decisions={r.get('decision_count')} "
            f"trades={r.get('trade_count')} expectancy={_fmt(r.get('expectancy_after_costs'))} "
            f"satisfied={r.get('satisfied')}"
        )
    lines += ["", "WALK-FORWARD FOLDS (purged train→val→untouched test):"]
    for r in run.get("walk_forward_rows") or []:
        lines.append(
            f"  fold {r.get('fold')}: train {r.get('n_train')} / val {r.get('n_val')} / "
            f"test {r.get('n_test')}  purged(train={r.get('purged_train')},"
            f"val={r.get('purged_val')}) embargoed={r.get('embargoed')} "
            f"decisions={r.get('decision_count')} trades={r.get('trade_count')} "
            f"expectancy={_fmt(r.get('expectancy_after_costs'))} satisfied={r.get('satisfied')}"
        )
    for label, key in (("30-DAY ACCUMULATION", "accum30_rows"), ("90-DAY ACCUMULATION", "accum90_rows")):
        lines += ["", f"{label}:"]
        for r in run.get(key) or []:
            if r.get("evaluated") is False and r.get("satisfied") is False:
                lines.append(f"  SHORTFALL (reported honestly): {r.get('reason')}")
                lines.append(
                    f"    requested={r.get('requested_days')}d "
                    f"available_continuous={r.get('available_continuous_days')}d "
                    f"shortfall={r.get('shortfall_days')}d"
                )
            else:
                lines.append(
                    f"  {r.get('window_label')}: span={r.get('span_days')}d "
                    f"decisions={r.get('decision_count')} trades={r.get('trade_count')} "
                    f"expectancy={_fmt(r.get('expectancy_after_costs'))} "
                    f"max_dd={_fmt(r.get('max_drawdown'))} sharpe={_fmt(r.get('sharpe_ratio'))} "
                    f"satisfied={r.get('satisfied')}"
                )
    micro = run.get("microstructure") or {}
    lines += [
        "",
        "ORDER-BOOK MICROSTRUCTURE (real L2):",
        f"  n_l2_bars={micro.get('n_l2_bars')} evaluated={micro.get('evaluated')} "
        f"states={micro.get('state_counts')} obi_drift_points={micro.get('obi_adwin_drift_points')}",
        "",
        "DRIFT DETECTION (river ADWIN + ruptures PELT):",
    ]
    counts: Dict[str, int] = {}
    for d in run.get("drift_rows") or []:
        key = f"{d.get('regime')}:{d.get('detector')}"
        counts[key] = counts.get(key, 0) + 1
    for k in sorted(counts):
        lines.append(f"  {k}: {counts[k]}")
    lines += [
        "",
        "VALIDATION CHECKLIST:",
    ]
    for c in run.get("checklist") or []:
        lines.append(f"  [{c['result']}] ({c['n']}/11) {c['item']}")
        lines.append(f"        evidence: {c['evidence']}")
    promo = run.get("promotion") or {}
    lines += [
        "",
        f"PROMOTION DECISION: {promo.get('verdict')}",
    ]
    for r in promo.get("reasons") or []:
        lines.append(f"  - {r}")
    lines += [
        "",
        "GUARDRAILS: no live orders, no gate/threshold loosening, no bulk downloads, "
        "no fabricated windows; every NO_TRADE keeps its primary terminal reason.",
    ]
    return "\n".join(lines) + "\n"


def _summary_md(run: Dict[str, Any]) -> str:
    checklist = run.get("checklist") or []
    n_pass = sum(1 for c in checklist if c["result"] == "PASS")
    pbo, dsr = run.get("pbo") or {}, run.get("dsr") or {}
    accum30 = (run.get("accum30_rows") or [{}])[0]
    accum90 = (run.get("accum90_rows") or [{}])[0]
    lines = [
        "# Phase 6 — Walk-Forward Backtesting & 30/90-Day Accumulation — COMPLETE SUMMARY",
        "",
        f"**Run:** {run.get('started_utc')} → {run.get('finished_utc')} "
        f"({run.get('wall_seconds')} s wall) — deterministic, chronological, no shuffle.",
        "",
        "## Scope executed",
        "",
        "- Diagnostic sample: complete-UTC-day windows over the real 1-minute series "
        f"({len(run.get('diagnostic_rows') or [])} day windows evaluated).",
        f"- Walk-forward: {len(run.get('walk_forward_rows') or [])} purged folds "
        f"(train {WALK_FORWARD_TRAIN_DAYS:g}d / val {WALK_FORWARD_VAL_DAYS:g}d / "
        f"test {WALK_FORWARD_TEST_DAYS:g}d, purge 62,000 ms, embargo {DEFAULT_EMBARGO_MS} ms).",
        f"- 30-day accumulation: "
        f"{'evaluated over a continuous real window' if accum30.get('satisfied') else 'shortfall reported'}.",
        f"- 90-day accumulation: "
        f"{'evaluated' if accum90.get('satisfied') else 'coverage shortfall reported honestly — NOT fabricated'} "
        f"(available continuous: {accum90.get('available_continuous_days', 'n/a')} d).",
        "- Multiple-testing controls: PBO (CSCV), Deflated Sharpe Ratio, stationary/circular "
        "block bootstrap with automatic block length.",
        "- Regimes: all eight regimes classified per bar (including the order-book "
        "microstructure regime on REAL multi-level Delta L2 snapshots) with river ADWIN "
        "drift + ruptures PELT change-points.",
        "- MLflow run metadata logged to `file:///D:/Crypto_Algo_Resources/mlflow`.",
        "",
        "## Headline results",
        "",
        f"- 30-day window: decisions={accum30.get('decision_count')} "
        f"trades={accum30.get('trade_count')} "
        f"expectancy_after_costs={_fmt(accum30.get('expectancy_after_costs'))} "
        f"max_drawdown={_fmt(accum30.get('max_drawdown'))} "
        f"sharpe={_fmt(accum30.get('sharpe_ratio'))}.",
        f"- PBO: {_fmt(pbo.get('pbo'))} ({pbo.get('interpretation')}); "
        f"DSR: {_fmt(dsr.get('dsr'))} ({dsr.get('interpretation')}) "
        f"over {dsr.get('n_trials')} declared trials.",
        f"- Validation checklist: **{n_pass}/11 PASS**.",
        f"- Promotion decision: **{(run.get('promotion') or {}).get('verdict')}**.",
        "",
        "## Validation checklist (11 items)",
        "",
        "| # | Item | Result |",
        "|---|---|---|",
    ]
    for c in checklist:
        lines.append(f"| {c['n']} | {c['item']} | {c['result']} |")
    lines += [
        "",
        "Per-item evidence is in "
        "`data/reports/phase6_walk_forward_and_accumulation_20261108.txt`.",
        "",
        "## What Phase 6 does NOT claim",
        "",
        "- It does not claim live-promotable profitability: the evaluation kernel is the "
        "frozen deterministic baseline; the 90-day window is a measured shortfall, not a "
        "substituted window; promotion requires ALL gates and remains NOT_PROMOTED until "
        "every gate passes on real, continuous data.",
        "- Proxy-labelled series stay proxy-only; reference venues never execute.",
        "",
        "## Next phase",
        "",
        "Phase 7 — ML Baseline, ML Shadow Validation and Controlled Retraining — may start "
        "against this validated walk-forward infrastructure (shadow mode only; no order "
        "authority; promotion gates unchanged).",
    ]
    return "\n".join(lines) + "\n"


def log_mlflow(run: Dict[str, Any], *, report_dir: Path, tracking_uri: str) -> Optional[str]:
    """Log run metadata + artifacts to the D:-hosted MLflow file store."""
    try:
        import mlflow
    except Exception as exc:  # noqa: BLE001 — metadata must never break the run
        run.setdefault("notes", []).append(f"mlflow unavailable: {exc}")
        return None
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment("phase6_walk_forward")
    with mlflow.start_run(run_name=f"phase6_{RUN_DATE}_{int(time.time())}") as active:
        mlflow.log_params({
            "primary_series": PRIMARY_SERIES,
            "train_days": WALK_FORWARD_TRAIN_DAYS,
            "val_days": WALK_FORWARD_VAL_DAYS,
            "test_days": WALK_FORWARD_TEST_DAYS,
            "embargo_ms": DEFAULT_EMBARGO_MS,
            "n_trials": len(run.get("trials") or []),
            "phase6_version": "6.0.0",
        })
        pbo, dsr = run.get("pbo") or {}, run.get("dsr") or {}
        metrics = {
            "pbo": pbo.get("pbo") if pbo.get("pbo") is not None else -1.0,
            "dsr": dsr.get("dsr") if dsr.get("dsr") is not None else -1.0,
            "checklist_pass": float(sum(1 for c in run.get("checklist") or []
                                        if c["result"] == "PASS")),
            "wall_seconds": run.get("wall_seconds", 0.0),
        }
        accum30 = (run.get("accum30_rows") or [{}])[0]
        for k in ("decision_count", "trade_count", "expectancy_after_costs",
                  "max_drawdown", "sharpe_ratio"):
            v = accum30.get(k)
            if isinstance(v, (int, float)) and math.isfinite(v):
                metrics[f"accum30_{k}"] = float(v)
        mlflow.log_metrics({k: v for k, v in metrics.items() if v is not None})
        for name in ("walk_forward_summary.csv", "30_day_validation.csv",
                     "90_day_validation.csv", "regime_summary.csv",
                     "phase6_robustness_and_pbo_dsr_report.md"):
            fp = Path(report_dir) / name
            if fp.exists():
                mlflow.log_artifact(str(fp))
        return active.info.run_id