"""Confluence research review — incumbent scorer is the confluence layer.

No new confluence score. No 3-of-5. SHADOW family counts must use
flow_independence.independent_family_slots. Does not import scorer/risk/exec.
"""
from __future__ import annotations

from typing import Dict, Mapping

DECISION_INFLUENCE = "NONE"

INCUMBENT_CONFLUENCE = "scoring.InstitutionalScorer.compute"
SHADOW_FAMILY_HELPER = "diagnostics.flow_independence.independent_family_slots"

CONFLUENCE_REVIEW: Dict[str, Dict[str, str]] = {
    "incumbent_scorer": {
        "provenance": INCUMBENT_CONFLUENCE,
        "verdict": "KEEP",
        "role": "PRODUCTION_WEIGHTED_CONFLUENCE",
        "notes": "GEX+CVD+OI/funding+liquidity+xex+vanna/charm; structure/orderflow deweighted 0",
    },
    "scorer_family_collapse": {
        "provenance": "InstitutionalScorer options_all_same GEX/Vanna/Charm",
        "verdict": "KEEP",
        "role": "PRODUCTION_DOUBLECOUNT_GUARD",
        "notes": "Do not replace with SHADOW family helper",
    },
    "shadow_family_slots": {
        "provenance": SHADOW_FAMILY_HELPER,
        "verdict": "KEEP",
        "role": "SHADOW_COUNT_ONLY",
        "notes": "Nested CVD/OFI/sweep/tape-vel cannot increment",
    },
    "three_of_five": {
        "provenance": "research / retail playbooks",
        "verdict": "REJECT",
        "role": "INVENTED_QUORUM",
        "notes": "Not a V3.3 contract",
    },
    "new_confluence_engine": {
        "provenance": "roadmap #5",
        "verdict": "REJECT",
        "role": "DUPLICATE_SCORE",
        "notes": "Would double-count incumbent weights",
    },
}

NO_NEW_CONFLUENCE_ENGINE = True


def row(key: str) -> Mapping[str, str]:
    return CONFLUENCE_REVIEW[key]
