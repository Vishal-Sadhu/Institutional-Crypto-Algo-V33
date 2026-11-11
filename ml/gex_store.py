"""Store-GEX readiness: diagnose, do not promote. Live DealerGEX unchanged."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Sequence

from diagnostics.feature_family_map import STORE_GEX_NOT_SCORE_READY
from ml.contracts import DECISION_INFLUENCE, STORE_GEX_REASON


def gex_store_readiness(inventory: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Summarize persisted deribit_net_gex_usd / deribit_gamma_flip. No promotion."""
    by_key: Dict[str, Dict[str, int]] = {k: {} for k in STORE_GEX_NOT_SCORE_READY}
    n_real_zero = 0
    n_real_nullish = 0
    for row in inventory:
        key = str(row.get("feature_key") or "")
        if key not in by_key:
            continue
        st = str(row.get("status") or "")
        by_key[key][st] = by_key[key].get(st, 0) + int(row.get("n") or 0)
    return {
        "score_ready": "NO",
        "role": "NOT_SCORE_READY",
        "reason": STORE_GEX_REASON,
        "keys": list(STORE_GEX_NOT_SCORE_READY),
        "status_counts": by_key,
        "n_real_zero_unresolved": n_real_zero,
        "n_real_null_unresolved": n_real_nullish,
        "live_dealer_gex_unchanged": True,
        "decision_influence": DECISION_INFLUENCE,
    }


def store_gex_not_score_ready() -> bool:
    return True
