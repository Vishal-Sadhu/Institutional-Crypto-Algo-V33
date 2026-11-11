from __future__ import annotations

import pytest

from .models import FeatureSnapshot, JoinStatus, LabelRow, ValidationSample
from .validation_core import (
    DEFAULT_MIN_HISTORY_MS,
    all_horizons_persist_ready_at,
    embargo_until_ms,
    history_sufficiency,
    join_one_second_feature,
    make_sample,
    non_overlapping_samples,
    path_complete_at,
    pearson_ic,
    purge_until_ms,
    select_closed_bucket,
    signal_edge_curve,
)


def feature(bucket: int, grid: int = 1_000) -> FeatureSnapshot:
    return FeatureSnapshot(
        bucket_ts_ms=bucket,
        grid_ms=grid,
        values={"x": 1.0},
    )


def label(t: int, h: int, ret: float) -> LabelRow:
    return LabelRow(label_ts_ms=t, horizon_ms=h, return_bps=ret)


def sample(t: int, h: int, signal: float = 1.0, ret: float = 1.0) -> ValidationSample:
    result = make_sample(t, h, feature(t - 1_000), label(t, h, ret), signal)
    assert result is not None
    return result


def test_one_second_left_edge_join():
    result = join_one_second_feature(10_000, feature(9_000))
    assert result.status == JoinStatus.JOINED


def test_bucket_equal_to_t_is_rejected():
    result = join_one_second_feature(10_000, feature(10_000))
    assert result.status == JoinStatus.INVALID
    assert result.reason == "REJECTED_FUTURE_BUCKET"


def test_missing_bucket_is_not_filled():
    result = join_one_second_feature(10_000, None)
    assert result.status == JoinStatus.MISSING


def test_other_grid_selects_closed_bucket_only():
    rows = [
        feature(0, 5_000),
        feature(5_000, 5_000),
        feature(10_000, 5_000),
    ]
    result = select_closed_bucket(10_000, rows)
    assert result.status == JoinStatus.JOINED
    assert result.feature is not None
    assert result.feature.bucket_ts_ms == 5_000


def test_path_completion():
    assert path_complete_at(100_000, 5_000, 2_000) == 107_000


def test_all_horizon_persistence_is_62_seconds():
    assert all_horizons_persist_ready_at(1_000_000) == 1_062_000


def test_overlapping_samples_are_reduced_by_horizon_stride():
    rows = [
        sample(0, 5_000),
        sample(1_000, 5_000),
        sample(5_000, 5_000),
        sample(10_000, 5_000),
    ]
    reduced = non_overlapping_samples(rows)
    assert [x.anchor_ts_ms for x in reduced] == [0, 5_000, 10_000]


def test_different_horizons_are_sampled_independently():
    rows = [sample(0, 5_000), sample(0, 15_000)]
    reduced = non_overlapping_samples(rows)
    assert len(reduced) == 2


def test_purge_is_separate_from_embargo():
    assert purge_until_ms(1_000_000) == 1_062_000
    assert embargo_until_ms(1_000_000, 0) == 1_000_000
    assert embargo_until_ms(1_000_000, 300_000) == 1_300_000


def test_insufficient_history():
    rows = [sample(0, 5_000), sample(1_000, 5_000)]
    result = history_sufficiency(rows)
    assert result.status.value == "INSUFFICIENT_HISTORY"


def test_sufficient_history():
    rows = [
        sample(0, 5_000),
        sample(DEFAULT_MIN_HISTORY_MS, 5_000),
    ]
    result = history_sufficiency(rows)
    assert result.status.value == "READY"


def test_no_neutral_fill_for_missing_label():
    result = make_sample(
        10_000,
        5_000,
        feature(9_000),
        LabelRow(10_000, 5_000, None),
        signal=1.0,
    )
    assert result is None


def test_pearson_ic_uses_raw_return():
    rows = [sample(0, 5_000, signal=1.0, ret=1.0), sample(1_000, 5_000, signal=2.0, ret=2.0)]
    assert pearson_ic(rows) == pytest.approx(1.0)


def test_signal_edge_curve_is_not_named_pnl():
    rows = [
        sample(0, 5_000, signal=2.0, ret=1.0),
        sample(1_000, 5_000, signal=-1.0, ret=-1.0),
    ]
    curve = signal_edge_curve(rows)
    assert curve[0].edge == 2.0
    assert curve[1].edge == 1.0
    assert curve[1].cumulative_edge == 3.0
    assert hasattr(curve[0], "cumulative_edge")
