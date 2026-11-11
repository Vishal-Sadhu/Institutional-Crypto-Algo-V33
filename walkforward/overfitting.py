"""Phase 6 — multiple-testing and dependence-aware uncertainty controls.

Three independent controls, each with its own failure mode made explicit:

* **PBO (Probability of Backtest Overfitting)** — Bailey, Borwein, López de
  Prado & Zhu (2014), Combinatorially Symmetric Cross-Validation. The trial
  matrix is split into S contiguous time blocks; every combination of S/2
  blocks forms an in-sample set with its complement out-of-sample. PBO is the
  fraction of splits where the in-sample winner ranks below the OOS median.
* **DSR (Deflated Sharpe Ratio)** — López de Prado (2014). Deflates an observed
  Sharpe for the number of trials, the variance of trial Sharpe ratios, and the
  skewness/kurtosis of the return series.
* **Stationary / block bootstrap** — Politis & Romano (1994) stationary
  bootstrap and the circular block bootstrap, giving dependence-aware
  confidence intervals on expectancy and Sharpe. IID resampling is NOT used as
  the headline interval because trade returns are serially dependent.

All three are deterministic given a seed, and all three return ``None`` rather
than a fabricated number when the sample or trial count cannot support them.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy import stats as _st

# Minimum sample sizes below which a control is reported as unsupported.
MIN_PBO_TRIALS = 2
MIN_PBO_BLOCKS = 4
MIN_DSR_TRIALS = 2
MIN_BOOTSTRAP_OBS = 10


class InsufficientSample(ValueError):
    """Raised when a control cannot be computed honestly on this sample."""


# ══════════════════════════════════════════════════════════════════════════════
#  PBO — Combinatorially Symmetric Cross-Validation
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class PBOResult:
    pbo: Optional[float]
    n_trials: int
    n_blocks: int
    n_splits: int
    logits: List[float] = field(default_factory=list)
    oos_ranks: List[float] = field(default_factory=list)
    is_best_trial: List[int] = field(default_factory=list)
    supported: bool = True
    reason: str = ""

    @property
    def interpretation(self) -> str:
        if not self.supported or self.pbo is None:
            return f"unsupported: {self.reason}"
        if self.pbo >= 0.5:
            return "overfit: in-sample winner is no better than a coin flip OOS"
        if self.pbo >= 0.25:
            return "elevated overfitting risk"
        return "low overfitting risk"

    def as_row(self) -> dict:
        return {
            "pbo": None if self.pbo is None else round(self.pbo, 6),
            "n_trials": self.n_trials,
            "n_blocks": self.n_blocks,
            "n_splits": self.n_splits,
            "supported": self.supported,
            "interpretation": self.interpretation,
            "reason": self.reason,
        }


def _sharpe_of_row(row: np.ndarray) -> float:
    arr = np.asarray(row, dtype=float)
    arr = arr[np.isfinite(arr)]
    if arr.size < 2:
        return 0.0
    sd = float(np.std(arr, ddof=1))
    if sd == 0.0 or not math.isfinite(sd):
        return 0.0
    return float(np.mean(arr) / sd)


def probability_of_backtest_overfitting(
    trial_returns: np.ndarray,
    *,
    n_blocks: int = 10,
    max_splits: Optional[int] = 2000,
) -> PBOResult:
    """PBO via CSCV over a (n_trials x n_periods) matrix of trial returns.

    Blocks are CONTIGUOUS in time — never shuffled — because the whole point is
    to preserve the serial structure of the return series.
    """
    mat = np.asarray(trial_returns, dtype=float)
    if mat.ndim != 2:
        raise InsufficientSample("trial_returns must be a 2-D (trials x periods) matrix")
    n_trials, n_periods = mat.shape
    if n_trials < MIN_PBO_TRIALS:
        return PBOResult(None, n_trials, n_blocks, 0, supported=False,
                         reason=f"needs >= {MIN_PBO_TRIALS} trials")
    if n_blocks < MIN_PBO_BLOCKS:
        return PBOResult(None, n_trials, n_blocks, 0, supported=False,
                         reason=f"needs >= {MIN_PBO_BLOCKS} blocks")
    if n_blocks % 2 != 0:
        n_blocks -= 1  # CSCV needs an even block count
    if n_periods < n_blocks:
        return PBOResult(None, n_trials, n_blocks, 0, supported=False,
                         reason=f"needs >= {n_blocks} periods, has {n_periods}")

    # Contiguous blocks of (near-)equal length.
    bounds = [int(round(i * n_periods / n_blocks)) for i in range(n_blocks + 1)]
    blocks = [mat[:, bounds[i]:bounds[i + 1]] for i in range(n_blocks) if bounds[i + 1] > bounds[i]]
    if len(blocks) < MIN_PBO_BLOCKS:
        return PBOResult(None, n_trials, len(blocks), 0, supported=False,
                         reason="block construction produced too few blocks")

    half = len(blocks) // 2
    combos = list(itertools.combinations(range(len(blocks)), half))
    if max_splits is not None and len(combos) > int(max_splits):
        # Deterministic thinning: evenly spaced indices, never random.
        step = len(combos) / float(max_splits)
        combos = [combos[int(i * step)] for i in range(int(max_splits))]

    logits: List[float] = []
    oos_ranks: List[float] = []
    is_best: List[int] = []
    for combo in combos:
        is_idx = list(combo)
        oos_idx = [i for i in range(len(blocks)) if i not in combo]
        if not is_idx or not oos_idx:
            continue
        is_mat = np.concatenate([blocks[i] for i in is_idx], axis=1)
        oos_mat = np.concatenate([blocks[i] for i in oos_idx], axis=1)
        is_sharpe = np.array([_sharpe_of_row(is_mat[t]) for t in range(n_trials)])
        oos_sharpe = np.array([_sharpe_of_row(oos_mat[t]) for t in range(n_trials)])
        best = int(np.argmax(is_sharpe))
        is_best.append(best)
        # Relative rank of the IS winner within the OOS distribution.
        rank = float(_st.rankdata(oos_sharpe, method="average")[best]) / float(n_trials)
        rank = min(max(rank, 1e-6), 1.0 - 1e-6)
        oos_ranks.append(rank)
        logits.append(float(math.log(rank / (1.0 - rank))))

    if not logits:
        return PBOResult(None, n_trials, len(blocks), 0, supported=False,
                         reason="no valid splits")
    pbo = float(np.mean([1.0 if lam <= 0.0 else 0.0 for lam in logits]))
    return PBOResult(
        pbo=pbo,
        n_trials=n_trials,
        n_blocks=len(blocks),
        n_splits=len(logits),
        logits=logits,
        oos_ranks=oos_ranks,
        is_best_trial=is_best,
        supported=True,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  DSR — Deflated Sharpe Ratio
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class DSRResult:
    dsr: Optional[float]
    observed_sharpe: Optional[float]
    expected_max_sharpe: Optional[float]
    n_trials: int
    skew: Optional[float]
    kurtosis: Optional[float]
    supported: bool = True
    reason: str = ""

    @property
    def interpretation(self) -> str:
        if not self.supported or self.dsr is None:
            return f"unsupported: {self.reason}"
        if self.dsr >= 0.95:
            return "significant after deflation for multiple testing"
        if self.dsr >= 0.90:
            return "marginal after deflation"
        return "not significant after deflation"

    def as_row(self) -> dict:
        return {
            "dsr": None if self.dsr is None else round(self.dsr, 6),
            "observed_sharpe": None if self.observed_sharpe is None else round(self.observed_sharpe, 6),
            "expected_max_sharpe": None if self.expected_max_sharpe is None else round(self.expected_max_sharpe, 6),
            "n_trials": self.n_trials,
            "skew": None if self.skew is None else round(self.skew, 6),
            "kurtosis": None if self.kurtosis is None else round(self.kurtosis, 6),
            "supported": self.supported,
            "interpretation": self.interpretation,
            "reason": self.reason,
        }


def deflated_sharpe_ratio(
    returns: Sequence[float],
    *,
    n_trials: int,
    trial_sharpe_variance: Optional[float] = None,
    periods_per_year: int = 365,
) -> DSRResult:
    """Deflated Sharpe Ratio (López de Prado 2014).

    ``DSR = Phi( ((SR - SR0) * sqrt(n-1)) / sqrt(1 - g1*SR + ((g2-1)/4)*SR^2) )``

    where ``SR0`` is the expected maximum Sharpe from ``n_trials`` independent
    trials and ``g1``/``g2`` are the skewness and (non-excess) kurtosis of the
    return series. The observed Sharpe is per-period (not annualised), which is
    the convention the formula requires.
    """
    arr = np.asarray([r for r in returns if r is not None and math.isfinite(float(r))], dtype=float)
    if arr.size < 3:
        return DSRResult(None, None, None, n_trials, None, None, supported=False,
                         reason="needs >= 3 observations")
    if n_trials < MIN_DSR_TRIALS:
        return DSRResult(None, None, None, n_trials, None, None, supported=False,
                         reason=f"needs >= {MIN_DSR_TRIALS} trials to deflate")

    sd = float(np.std(arr, ddof=1))
    if sd == 0.0 or not math.isfinite(sd):
        return DSRResult(None, None, None, n_trials, None, None, supported=False,
                         reason="zero-variance return series")
    sr = float(np.mean(arr) / sd)
    g1 = float(_st.skew(arr, bias=False))
    g2 = float(_st.kurtosis(arr, fisher=False, bias=False))

    var_sr = float(trial_sharpe_variance) if trial_sharpe_variance is not None else 1.0
    if var_sr <= 0 or not math.isfinite(var_sr):
        var_sr = 1.0
    # Expected maximum of n_trials iid standard normals (Bailey/LdP approximation).
    euler = 0.5772156649015329
    n = float(n_trials)
    z1 = float(_st.norm.ppf(1.0 - 1.0 / n))
    z2 = float(_st.norm.ppf(1.0 - 1.0 / (n * math.e)))
    sr0 = math.sqrt(var_sr) * ((1.0 - euler) * z1 + euler * z2)

    denom_sq = 1.0 - g1 * sr + ((g2 - 1.0) / 4.0) * sr**2
    if denom_sq <= 0 or not math.isfinite(denom_sq):
        return DSRResult(None, sr, sr0, n_trials, g1, g2, supported=False,
                         reason="non-positive variance term in DSR denominator")
    z = (sr - sr0) * math.sqrt(arr.size - 1) / math.sqrt(denom_sq)
    dsr = float(_st.norm.cdf(z))
    return DSRResult(dsr, sr, sr0, n_trials, g1, g2, supported=True)


# ══════════════════════════════════════════════════════════════════════════════
#  Block bootstrap — dependence-aware confidence intervals
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class BootstrapResult:
    statistic: str
    point: Optional[float]
    ci_low: Optional[float]
    ci_high: Optional[float]
    level: float
    method: str
    block_length: int
    n_boot: int
    supported: bool = True
    reason: str = ""

    def as_row(self) -> dict:
        return {
            "statistic": self.statistic,
            "point": None if self.point is None else round(self.point, 8),
            "ci_low": None if self.ci_low is None else round(self.ci_low, 8),
            "ci_high": None if self.ci_high is None else round(self.ci_high, 8),
            "level": self.level,
            "method": self.method,
            "block_length": self.block_length,
            "n_boot": self.n_boot,
            "supported": self.supported,
            "reason": self.reason,
        }


def optimal_block_length(returns: Sequence[float], max_frac: float = 0.25) -> int:
    """Block length from the first lag where autocorrelation is insignificant.

    A simple, deterministic, documented rule (not a black box): start at 1 and
    grow while |ACF| exceeds the 95% white-noise band ``1.96/sqrt(n)``.
    """
    arr = np.asarray([r for r in returns if r is not None and math.isfinite(float(r))], dtype=float)
    n = arr.size
    if n < MIN_BOOTSTRAP_OBS:
        return 1
    centred = arr - np.mean(arr)
    denom = float(np.dot(centred, centred))
    if denom <= 0:
        return 1
    band = 1.96 / math.sqrt(n)
    limit = max(1, int(n * max_frac))
    best = 1
    for lag in range(1, limit + 1):
        acf = float(np.dot(centred[:-lag], centred[lag:]) / denom)
        if abs(acf) <= band:
            break
        best = lag + 1
    return max(1, best)


def stationary_bootstrap_indices(
    n: int, block_length: int, rng: np.random.Generator
) -> np.ndarray:
    """Politis–Romano stationary bootstrap index draw (geometric block lengths)."""
    if n <= 0:
        return np.array([], dtype=int)
    p = 1.0 / max(1, int(block_length))
    idx = np.empty(n, dtype=int)
    idx[0] = int(rng.integers(0, n))
    for i in range(1, n):
        if rng.random() < p:
            idx[i] = int(rng.integers(0, n))
        else:
            idx[i] = (idx[i - 1] + 1) % n
    return idx


def circular_block_bootstrap_indices(
    n: int, block_length: int, rng: np.random.Generator
) -> np.ndarray:
    """Circular block bootstrap: fixed-length blocks, wrapped at the boundary."""
    if n <= 0:
        return np.array([], dtype=int)
    L = max(1, min(int(block_length), n))
    n_blocks = int(math.ceil(n / L))
    starts = rng.integers(0, n, size=n_blocks)
    idx = np.concatenate([(int(s) + np.arange(L)) % n for s in starts])
    return idx[:n]


def block_bootstrap_ci(
    returns: Sequence[float],
    *,
    statistic: str = "expectancy",
    level: float = 0.95,
    n_boot: int = 2000,
    block_length: Optional[int] = None,
    method: str = "stationary",
    seed: int = 20261107,
    periods_per_year: int = 365,
) -> BootstrapResult:
    """Dependence-aware CI for expectancy or Sharpe via block bootstrap."""
    arr = np.asarray([r for r in returns if r is not None and math.isfinite(float(r))], dtype=float)
    n = arr.size
    if n < MIN_BOOTSTRAP_OBS:
        return BootstrapResult(statistic, None, None, None, level, method, 0, 0,
                               supported=False, reason=f"needs >= {MIN_BOOTSTRAP_OBS} observations")
    if not 0.0 < level < 1.0:
        raise ValueError("level must be in (0, 1)")
    L = int(block_length) if block_length is not None else optimal_block_length(arr)
    L = max(1, min(L, n))
    rng = np.random.default_rng(int(seed))

    def _stat(x: np.ndarray) -> float:
        if statistic == "expectancy":
            return float(np.mean(x))
        if statistic == "sharpe":
            sd = float(np.std(x, ddof=1))
            if sd == 0.0 or not math.isfinite(sd):
                return 0.0
            return float(np.mean(x) / sd * math.sqrt(periods_per_year))
        if statistic == "total":
            return float(np.sum(x))
        raise ValueError(f"unknown statistic {statistic!r}")

    point = _stat(arr)
    draws = np.empty(int(n_boot), dtype=float)
    for b in range(int(n_boot)):
        if method == "stationary":
            idx = stationary_bootstrap_indices(n, L, rng)
        elif method == "circular":
            idx = circular_block_bootstrap_indices(n, L, rng)
        elif method == "iid":
            idx = rng.integers(0, n, size=n)
        else:
            raise ValueError(f"unknown bootstrap method {method!r}")
        draws[b] = _stat(arr[idx])
    alpha = (1.0 - level) / 2.0
    lo = float(np.quantile(draws, alpha))
    hi = float(np.quantile(draws, 1.0 - alpha))
    return BootstrapResult(statistic, point, lo, hi, level, method, L, int(n_boot), supported=True)


def bootstrap_report(
    returns: Sequence[float],
    *,
    n_boot: int = 2000,
    seed: int = 20261107,
) -> Dict[str, Any]:
    """Expectancy and Sharpe CIs under stationary, circular and IID resampling.

    The IID interval is included only as a contrast: if it is materially
    narrower than the block intervals, the series is serially dependent and the
    IID interval would have overstated significance.
    """
    out: Dict[str, Any] = {"block_length": optimal_block_length(returns)}
    for stat in ("expectancy", "sharpe"):
        for method in ("stationary", "circular", "iid"):
            res = block_bootstrap_ci(
                returns, statistic=stat, method=method, n_boot=n_boot, seed=seed
            )
            out[f"{stat}_{method}"] = res.as_row()
    return out
