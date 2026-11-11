TITLE: VPIN — Volume-Synchronized Probability of Informed Trading

AUTHOR / ORGANIZATION: David Easley, Marcos M. López de Prado, Maureen O’Hara

SOURCE_TYPE: PRIMARY_PAPER

OFFICIAL_URL / SOURCE_URL:
- *Review of Financial Studies* 25(5) 2012: 1457–1493
- NYU Stern PDF used this session: https://www.stern.nyu.edu/sites/default/files/assets/documents/con_035928.pdf
  (working paper / posted version; VPIN trademark note in PDF)

PUBLICATION_DATE: 2012 (RFS)

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: PRIMARY

RELEVANT_V3_2_PHASE: Phase 1B / flow research (not started as VPIN)

==================================================

WHY_RELEVANT_TO_V3_2:

Toxic flow / adverse selection candidate. Not in current Batch-1 as VPIN.

==================================================

KEY_CONCEPTS:

Volume clock: equal-volume buckets of size V (excess trade spills to next bucket).

Order imbalance in bucket τ approximated from classified buy vs sell volume.

Paper’s VPIN (eq. 9 in the Stern PDF, §2.4): average absolute imbalance over n buckets divided by V (volume-synchronized PIN / toxicity).

**Initial specification in the paper:** V = 1/50 of average daily volume; n = 50 ≈ one average day. Authors state robustness to a wide range of V,n — **not a V3.2 production constant**.

Classification: paper develops **bulk volume classification (BVC)** vs tick rules; BVC uses time-bar ΔP and Φ(ΔP/σ). Applying BVC needs a bar size — another free parameter.

Requires classified buy/sell volume. Deribit provides taker `direction`; Delta L2 snapshots do not provide L3.

==================================================

RULES / FORMULAS:

From Stern PDF §2.4 (same algebra as RFS):

VPIN ≈ (1/n) Σ_{τ=1}^{n} |V^B_τ − V^S_τ| / V

Variables: V bucket volume (shares/contracts/USD — **must match feed units**); V^B, V^S classified volumes in bucket; n window length.

Assumptions: volume buckets ≈ information-time; classification error exists (paper acknowledges misclassification).

Sign: absolute imbalance → VPIN in [0,1] if volumes partition V.

==================================================

ASSUMPTIONS:

Crypto 24x7 vs E-mini RTH used in the paper. USD inverse perp amount vs share volume.

==================================================

FAILURE_MODES / LIMITATIONS:

Parameter fishing on V and n. Flash-crash narrative is equity-index futures, not BTC perps. Patent/trademark notes in PDF — legal use is a product question, not a math question.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Bucket V using future volume to set “1/50 ADV” can leak if ADV includes the test day. Use causal rolling ADV ending at T.

==================================================

DATA REQUIREMENTS:

Trades with size + buy/sell classification; or time bars + BVC. L2-only feed is insufficient for tick-rule VPIN.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: signed trades (Deribit direction); CVD **proxy**.
PARTIAL: none as VPIN.
MISSING: VPIN feature.
BLOCKED: claiming VPIN from L2 snapshots alone.
RESEARCH_ONLY: until Phase 1B research + shadow.

==================================================

EXACTNESS / PROVENANCE:

EXACT: if implemented per paper with documented V,n, classification.
PROXY: CVD intensity as toxicity substitute.
BLOCKED: L3-free tick VPIN.

==================================================

IMPLEMENTATION IMPLICATIONS:

Do not add VPIN to scorer. No code this task.

==================================================

OPEN QUESTIONS:

Contract-unit choice for V on BTC-PERPETUAL (USD amount).

==================================================

SOURCE_NOTES:

Easley, López de Prado, O’Hara, RFS 2012. keywords: VPIN, BVC, volume bucket, toxicity, PIN
