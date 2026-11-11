"""V3.3 diagnostic CSV journal. Separate from V3.2 PAPER signal/trade CSVs."""
from __future__ import annotations

import csv
import os
from pathlib import Path
from typing import Any, Dict, Iterable, Sequence

TAPE_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "status_1s", "status_5s", "status_delta", "status_deribit", "last_trade_age_ms",
    "signed_notional_1s", "signed_notional_5s",
    "aggressor_buy_ratio_1s", "aggressor_buy_ratio_5s",
    "aggressor_sell_ratio_1s", "aggressor_sell_ratio_5s",
    "trade_count_1s", "trade_count_5s",
    "large_print_count_1s", "large_print_count_5s", "large_print_usd",
    "fail_closed",
]

L2_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module", "symbol",
    "status", "book_age_ms", "mid", "fail_closed",
    "bid_notional_0p3pct", "ask_notional_0p3pct", "imbalance_0p3pct",
    "bid_depletion_0p3pct", "ask_depletion_0p3pct", "bid_ewma_0p3pct", "ask_ewma_0p3pct",
    "bid_notional_0p5pct", "ask_notional_0p5pct", "imbalance_0p5pct",
    "bid_depletion_0p5pct", "ask_depletion_0p5pct", "bid_ewma_0p5pct", "ask_ewma_0p5pct",
    "bid_notional_1p0pct", "ask_notional_1p0pct", "imbalance_1p0pct",
    "bid_depletion_1p0pct", "ask_depletion_1p0pct", "bid_ewma_1p0pct", "ask_ewma_1p0pct",
]

SHADOW_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "btc_price",
    "signed_notional_1s", "signed_notional_5s",
    "aggressor_buy_ratio_1s", "aggressor_sell_ratio_1s",
    "tape_accel_1s", "large_print_count_1s", "large_print_count_5s",
    "imbalance_0p3pct", "bid_depletion_0p3pct", "ask_depletion_0p3pct",
    "bid_replenish_0p3pct", "ask_replenish_0p3pct",
    "leader", "leader_dir", "lag_ms",
    "bull_pressure", "bear_pressure", "state", "freshness",
    "tape_status_1s", "tape_status_5s", "l2_status", "lead_status",
    "families_bull", "families_bear", "reason",
    "fail_closed", "l2_liquidity_ok",
    "bull_stage", "bear_stage", "regime", "regime_rv_bps",
    "event_id", "event_new", "event_age_ms", "event_entry_price",
]

CHALLENGER_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "underlying",
    "challenger_total", "challenger_total_status",
    "store_gex_score_ready", "residual_status",
    "n_real", "n_missing", "n_stale", "n_partial", "n_observed",
    "payload_json", "fail_closed",
]

EXIT_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "symbol", "side", "entry_price", "current_price", "position_age_ms",
    "incumbent_stop", "proposed_stop", "proposed_stop_status",
    "raw_candidate_stop", "ratcheted_candidate_stop",
    "incumbent_tp", "proposed_tp", "proposed_tp_status",
    "high_water", "low_water", "proposed_trail", "proposed_trail_status",
    "exit_candidate", "exit_reason", "which_stop_would_fire",
    "price_status", "data_quality_status", "stale_status",
    "regime_status", "confidence_status", "time_exit_status",
    "persistence_status",
    "volatility_metric", "volatility_status", "structure_anchor",
    "liquidity_metric", "liquidity_status",
    "mae_usd", "mfe_usd", "mae_mfe_status",
    "inputs_used", "inputs_missing",
    "decision_influence", "fail_closed",
    "favorable_move", "pullback_from_hwm_or_lwm",
    "max_pullback_since_peak", "max_pullback_lifetime", "last_survived_pullback",
    "incumbent_target_hit", "post_incumbent_target_mfe",
    "profit_left_after_incumbent_target", "max_pullback_after_target",
    "first_target_hit_ts_ms", "first_target_hit_price",
    "raw_candidate_trail", "ratcheted_candidate_trail",
    "trail_distance", "trail_status",
    "structure_status", "structure_exit_status",
    "microstructure_status", "runner_status",
    "initial_stop_status", "premature_exit_status", "calibration_status",
    "counterfactual_trail_status", "continuation_status", "path_side",
    "risk_distance", "current_r", "mfe_r", "mfe_reached_2r", "mfe_reached_3r",
    "unrealised_pnl", "risk_usd", "state_version", "pullback_sample_status",
]

LEAD_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "status", "status_delta_l1", "status_deribit_l1",
    "delta_mid", "deribit_mid", "delta_age_ms", "deribit_age_ms",
    "leader", "leader_dir", "lag_ms",
    "delta_ret_1s_pct", "deribit_ret_1s_pct", "divergence_1s_pct",
    "delta_ret_5s_pct", "deribit_ret_5s_pct", "divergence_5s_pct",
    "excursion_pct", "fail_closed",
]

SIZING_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "symbol", "side", "entry_price", "stop_price",
    "stop_distance_usd", "stop_distance_pct",
    "current_paper_equity", "paper_equity_source",
    "declared_risk_pct", "raw_1r_usd",
    "raw_risk_qty", "raw_risk_notional",
    "vol_factor", "conviction_factor", "liquidity_factor",
    "conviction_score", "atr_pct", "liquidity_score", "conviction_changed_qty",
    "post_factor_qty",
    "notional_cap_pct", "notional_cap_usd", "notional_cap_qty",
    "remaining_risk_usd", "open_risk_usd", "reservations_count",
    "current_open_positions", "max_positions",
    "size_override", "size_override_applied",
    "compute_position_size_uses_remaining_risk",
    "dual_planner_may_use_remaining_risk",
    "remaining_open_risk_status", "remaining_risk_would_bind",
    "incumbent_final_qty", "incumbent_final_notional",
    "incumbent_effective_risk_usd", "incumbent_effective_risk_pct_equity",
    "binding_rule",
    "spread_pct", "liquidity_snapshot", "liquidity_status",
    "atr_effect_status", "high_conviction_status", "available_capital_status",
    "gate_degraded", "outcome", "block_reason", "sizing_status", "stale_status",
    "decision_influence", "fail_closed",
]

LOCATION_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "underlying", "symbol", "mid", "mid_status", "utc_date", "day_calendar",
    "current_day_high", "current_day_low", "current_day_status",
    "current_day_source", "current_day_n_obs", "official_day_ohlc_status",
    "previous_day_high", "previous_day_low", "previous_day_status",
    "previous_day_date",
    "session_high", "session_low", "session_status",
    "range_position", "range_position_status", "range_basis",
    "structure_state", "structure_state_status",
    "bos", "bos_status", "failed_bos", "failed_bos_status",
    "sweep_evidence_proxy", "sweep_evidence_status", "sweep_provenance",
    "reclaim", "reclaim_status",
    "gamma_flip", "distance_to_flip", "distance_to_flip_pct",
    "distance_to_flip_status", "distance_to_flip_source",
    "gex_valid", "flip_valid", "flip_method", "gex_regime", "net_gex_usd",
    "above_flip", "gex_context", "store_gex_score_ready",
    "state_version", "decision_influence", "fail_closed",
]

SESSION_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "underlying", "symbol", "mid", "mid_status",
    "session_name", "session_role", "overlap_status", "active_windows",
    "session_start_ts", "session_end_ts", "session_state", "session_status",
    "boundary_status", "calendar_status", "holiday_calendar_status",
    "india_role", "tz_status_json",
    "opening_mid", "opening_mid_status", "opening_mid_source",
    "session_high", "session_low", "session_high_status", "session_low_status",
    "extrema_source_high", "extrema_source_low", "extrema_provenance",
    "session_n_obs", "coverage_status",
    "current_range_position", "range_position_status",
    "prior_session_high", "prior_session_low",
    "prior_high_diff", "prior_low_diff",
    "prior_interaction_label", "prior_interaction_status",
    "prior_interaction_semantic",
    "first_sweep_proxy", "first_sweep_status", "first_sweep_semantic",
    "sweep_evidence_proxy", "sweep_evidence_status", "sweep_provenance",
    "impulse", "impulse_status",
    "reclaim", "reclaim_status",
    "cvd_session_sum", "cvd_status", "cvd_key",
    "oi_change", "oi_status", "oi_key",
    "volatility_response", "volatility_response_status",
    "gex_context", "gex_regime", "gex_valid", "gex_context_at_open",
    "location_range_position", "location_day_high", "location_day_low",
    "location_structure_status", "location_state_at_open_json",
    "clock_bias", "clock_bias_status",
    "session_pattern", "session_pattern_status",
    "state_version", "decision_influence", "fail_closed",
]

DAY_PATTERN_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "underlying", "symbol", "day_id", "utc_date", "day_calendar",
    "current_session", "session_sequence_so_far",
    "opening_location_context",
    "observed_day_high", "observed_day_low", "observed_day_status",
    "observed_day_source", "official_day_ohlc_status",
    "normalized_day_range_position", "range_position_status",
    "prior_session_interaction", "prior_interaction_semantic",
    "sweep_proxy_path", "sweep_provenance",
    "cvd_path", "oi_path", "gex_path", "gex_context",
    "volatility_path", "volatility_path_status",
    "location_state_path", "transition_count",
    "evidence_breakdown",
    "pattern_label", "pattern_status", "fingerprint_status",
    "clock_bias", "clock_bias_status",
    "impulse_status", "reclaim_status",
    "state_version", "decision_influence", "fail_closed",
]

MOVE_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "underlying", "symbol", "mid", "mid_status",
    "session_context", "session_sequence",
    "location_gex_context", "location_range_position",
    "location_day_high", "location_day_low", "day_id",
    "candidate_origin", "candidate_extreme_high", "candidate_extreme_low",
    "candidate_direction", "candidate_direction_status",
    "displacement_from_origin", "displacement_bps", "displacement_bps_unit",
    "normalized_displacement", "normalized_displacement_status",
    "velocity", "acceleration",
    "elapsed_from_origin_ms", "elapsed_status",
    "retracement_from_candidate_extreme", "retracement_status",
    "continuation_status",
    "cvd_delta", "cvd_status", "cvd_key",
    "oi_delta", "oi_status", "oi_key",
    "sweep_evidence_proxy", "sweep_evidence_status", "sweep_provenance",
    "first_sweep_proxy",
    "ofi_accel_proxy", "ofi_accel_status",
    "tape_velocity_1s", "tape_velocity_status",
    "gex_context", "gex_regime",
    "sequence_label", "sequence_status",
    "candidate_status", "boundary_status", "reason_codes",
    "state_version", "decision_influence", "fail_closed",
]

SEQUENCE_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "underlying", "symbol", "day_id",
    "session_context", "location_context",
    "obs_index", "emit", "causal_status",
    "tokens_json", "token_provenance_json",
    "candidate_direction", "displacement_bps", "velocity", "acceleration",
    "path_extreme_high", "path_extreme_low",
    "retracement_from_candidate_extreme",
    "cvd_delta", "oi_delta",
    "sweep_evidence_proxy", "sweep_provenance",
    "ofi_accel_proxy", "tape_velocity_1s",
    "gex_context", "day_pattern_context",
    "sequence_label", "sequence_status", "tape_status",
    "boundary_status", "candidate_status", "reason_codes",
    "state_version", "decision_influence", "fail_closed",
]

REGIME_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "underlying", "symbol",
    "dealer_gamma_context", "dealer_gamma_hint", "dealer_gamma_hint_semantic",
    "net_gex_usd", "above_flip", "gex_valid",
    "flow_family",
    "live_cvd_score", "live_cvd_delta_perp", "live_cvd_delta_spot",
    "live_cvd_composite", "live_cvd_status",
    "store_cvd", "store_cvd_key", "store_cvd_status", "store_cvd_note",
    "oi_delta", "oi_delta_status", "oi_level", "oi_level_status", "oi_level_kind",
    "spread_pct", "depth_05_usd", "depth_10_usd", "depth_20_usd",
    "slip_10k_bps", "slip_50k_bps", "slip_100k_bps",
    "ob_imbalance", "liquidity_score", "liquidity_status",
    "rv_bps_5m", "rv_bps_status", "rv_source",
    "delta_ret_1s_pct", "delta_ret_5s_pct",
    "move_displacement_bps", "move_velocity",
    "session_name", "overlap_status", "session_role",
    "location_range_position", "range_position_status",
    "price_trend_regime_status", "vol_regime_status",
    "oi_flat_status", "liquidity_regime_status",
    "independent_family_slots", "independent_family_count",
    "disagreement_flags", "disagreement_status",
    "state_version", "decision_influence", "fail_closed",
]

PATTERN_MEMORY_FIELDS = [
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "underlying", "symbol", "day_id", "utc_date",
    "emit", "tokens_json", "obs_index",
    "prior_exact_count", "same_day_n", "same_day_recurrence_status",
    "pattern_label", "pattern_label_status", "pattern_state",
    "similarity_status", "tape_source",
    "state_version", "decision_influence", "fail_closed",
]


class DiagnosticJournal:
    def __init__(self, datasets_dir: Path) -> None:
        self.root = Path(datasets_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.tape_path = self.root / "V33_TAPE_VELOCITY.csv"
        self.l2_path = self.root / "V33_L2_DEPTH.csv"
        self.lead_path = self.root / "V33_LEAD_LAG.csv"
        self.shadow_path = self.root / "V33_SHADOW_SIGNAL.csv"
        self.challenger_path = self.root / "V33_SHADOW_CHALLENGER.csv"
        self.exit_path = self.root / "V33_SHADOW_EXIT.csv"
        self.sizing_path = self.root / "V33_SHADOW_SIZING.csv"
        self.location_path = self.root / "V33_SHADOW_LOCATION.csv"
        self.session_path = self.root / "V33_SHADOW_SESSION.csv"
        self.day_pattern_path = self.root / "V33_SHADOW_DAY_PATTERN.csv"
        self.move_path = self.root / "V33_SHADOW_MOVE.csv"
        self.sequence_path = self.root / "V33_SHADOW_SEQUENCE.csv"
        self.regime_path = self.root / "V33_SHADOW_REGIME.csv"
        self.pattern_memory_path = self.root / "V33_SHADOW_PATTERN_MEMORY.csv"
        self._ensure(self.tape_path, TAPE_FIELDS)
        self._ensure(self.l2_path, L2_FIELDS)
        self._ensure(self.lead_path, LEAD_FIELDS)
        self._ensure(self.shadow_path, SHADOW_FIELDS)
        self._ensure(self.challenger_path, CHALLENGER_FIELDS)
        self._ensure(self.exit_path, EXIT_FIELDS)
        self._ensure(self.sizing_path, SIZING_FIELDS)
        self._ensure(self.location_path, LOCATION_FIELDS)
        self._ensure(self.session_path, SESSION_FIELDS)
        self._ensure(self.day_pattern_path, DAY_PATTERN_FIELDS)
        self._ensure(self.move_path, MOVE_FIELDS)
        self._ensure(self.sequence_path, SEQUENCE_FIELDS)
        self._ensure(self.regime_path, REGIME_FIELDS)
        self._ensure(self.pattern_memory_path, PATTERN_MEMORY_FIELDS)
        self.n_tape = 0
        self.n_l2 = 0
        self.n_lead = 0
        self.n_shadow = 0
        self.n_challenger = 0
        self.n_exit = 0
        self.n_sizing = 0
        self.n_location = 0
        self.n_session = 0
        self.n_day_pattern = 0
        self.n_move = 0
        self.n_sequence = 0
        self.n_regime = 0
        self.n_pattern_memory = 0

    @staticmethod
    def _ensure(path: Path, fields: Iterable[str]) -> None:
        """Create header or evolve columns. Never truncate existing data rows."""
        fields = list(fields)
        if not path.exists() or path.stat().st_size == 0:
            with path.open("w", encoding="utf-8", newline="") as fh:
                csv.DictWriter(fh, fieldnames=fields).writeheader()
            return
        with path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            header = list(reader.fieldnames or [])
            if header == fields:
                return
            rows = list(reader)
        extras = [c for c in header if c not in fields]
        merged = list(fields) + extras
        tmp = path.with_name(path.name + ".tmp_schema")
        with tmp.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=merged, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({k: row.get(k, "") for k in merged})
        os.replace(str(tmp), str(path))

    def _append(self, path: Path, fields: Sequence[str], row: Dict[str, Any]) -> None:
        clean = {k: row.get(k, "") for k in fields}
        with path.open("a", encoding="utf-8", newline="") as fh:
            csv.DictWriter(fh, fieldnames=list(fields)).writerow(clean)

    def write_tape(self, row: Dict[str, Any]) -> None:
        self._append(self.tape_path, TAPE_FIELDS, row)
        self.n_tape += 1

    def write_l2(self, row: Dict[str, Any]) -> None:
        self._append(self.l2_path, L2_FIELDS, row)
        self.n_l2 += 1

    def write_lead(self, row: Dict[str, Any]) -> None:
        self._append(self.lead_path, LEAD_FIELDS, row)
        self.n_lead += 1

    def write_shadow(self, row: Dict[str, Any]) -> None:
        self._append(self.shadow_path, SHADOW_FIELDS, row)
        self.n_shadow += 1

    def write_challenger(self, row: Dict[str, Any]) -> None:
        self._append(self.challenger_path, CHALLENGER_FIELDS, row)
        self.n_challenger += 1

    def write_exit(self, row: Dict[str, Any]) -> None:
        self._append(self.exit_path, EXIT_FIELDS, row)
        self.n_exit += 1

    def write_sizing(self, row: Dict[str, Any]) -> None:
        self._append(self.sizing_path, SIZING_FIELDS, row)
        self.n_sizing += 1

    def write_location(self, row: Dict[str, Any]) -> None:
        self._append(self.location_path, LOCATION_FIELDS, row)
        self.n_location += 1

    def write_session(self, row: Dict[str, Any]) -> None:
        self._append(self.session_path, SESSION_FIELDS, row)
        self.n_session += 1

    def write_day_pattern(self, row: Dict[str, Any]) -> None:
        self._append(self.day_pattern_path, DAY_PATTERN_FIELDS, row)
        self.n_day_pattern += 1

    def write_move(self, row: Dict[str, Any]) -> None:
        self._append(self.move_path, MOVE_FIELDS, row)
        self.n_move += 1

    def write_sequence(self, row: Dict[str, Any]) -> None:
        self._append(self.sequence_path, SEQUENCE_FIELDS, row)
        self.n_sequence += 1

    def write_regime(self, row: Dict[str, Any]) -> None:
        self._append(self.regime_path, REGIME_FIELDS, row)
        self.n_regime += 1

    def write_pattern_memory(self, row: Dict[str, Any]) -> None:
        self._append(self.pattern_memory_path, PATTERN_MEMORY_FIELDS, row)
        self.n_pattern_memory += 1
