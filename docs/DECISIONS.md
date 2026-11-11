# DECISIONS
**Project Root:** `E:\V33_Complete_Download\V 3.3`  
**Updated:** 2026-11-08 (official 3-pillar institutional architecture amendment)

---

## DECISION LOG

### DEC-001 — Agency-Agents Integration Classification
**Date:** 2026-10-18  
**Decision:** Agency-Agents (`E:\AI_Tools\agency-agents`) is classified as **role instruction definitions only**, NOT an executable multi-agent service.  
**Evidence:** Codebase-memory-mcp architecture shows 8,860 nodes — predominantly `Section` nodes (7,404) which are markdown sections, Bash (29 files), YAML (9 files), Python (4 files). Entry points are install/build scripts. README confirms it is a persona collection installed into coding assistants.  
**Impact:** No independent execution authority. Can provide role persona context if injected into an AI session. Cannot review code autonomously or execute independently.  
**Authority:** No delegation to agency-agents for any execution or review task.

---

### DEC-002 — Git Repository Initialization Required
**Date:** 2026-10-18  
**Decision:** Phase 0 formally BLOCKED on git initialization. The project has no `.git` directory.  
**Evidence:** `git -C "e:\V33_Complete_Download\V 3.3" status` → `fatal: not a git repository`  
**Impact:** Cannot freeze baseline commit, cannot create audit tag (P1-01), cannot record deployment identity (P8-04).  
**Required action:** `git init` + `.gitignore` (protecting data/, secrets, logs) + initial commit before Phase 0 proceeds.  
**Authority:** User must authorize or execute `git init` — this changes the project structure.

---

### DEC-003 — Mathematical Appendix Not Located
**Date:** 2026-10-18  
**Decision:** The roadmap references "four supplied files" including a mathematical appendix. Only three files located. P0-01 is marked partial.  
**Evidence:** `Get-ChildItem "e:\V33_Complete_Download\V 3.3" -Filter "*.docx" -Recurse` → found only 2 docx files. `knowledge-base/` contains roadmap.docx, roadmap.md, and two Research .txt files.  
**Hypothesis:** The mathematical appendix may be one of `knowledge-base/Research 1 A.txt` or `knowledge-base/Research 2.txt` — to be verified.  
**Required action:** Inspect Research txt files to determine if either constitutes the math appendix.

---

### DEC-004 — Graft as Primary Codebase Navigation Tool
**Date:** 2026-10-18  
**Decision:** Use `graft` CLI as the primary codebase navigation tool per AGENTS.md instructions. Use `codebase-memory-mcp` for cross-project queries and architectural overviews.  
**Evidence:** Graft map confirmed operational with 154 files indexed. `graft ask` returns ranked nodes with exact file:line spans and inlined code.  
**Impact:** All code navigation queries should start with `graft ask` or `graft skeleton` before opening source files.

---

### DEC-005 — Hyperresearch Status
**Date:** 2026-10-18  
**Decision:** Hyperresearch is available as a real executable research tool but has NOT been invoked or configured for this project yet.  
**Evidence:** CLI at `E:/AI_Tools/Hyperresearch/cli.py` confirmed. Packages include `ag2`, `deepagents`, `arxiv`, `ddgs` (DuckDuckGo search).  
**Planned use:** Research tasks such as Tardis coverage verification, exchange API documentation, academic paper lookup.  
**Boundary:** Hyperresearch output = research documents. NOT numeric signals, NOT trading decisions.

---

### DEC-006 — Data Source Hierarchy (Per Roadmap, Non-Negotiable)
**Date:** 2026-10-18  
**Superseded in part:** DEC-017 (2026-11-08) upgrades Binance Futures, with explicit Bybit fallback, from offline proxy-only status to an active global perpetual reference/filter venue. The original text is retained for audit history.  
**Decision:** Confirmed and recorded the non-negotiable data source hierarchy:
1. **Delta** = Primary execution venue (live signals, trading)
2. **Deribit** = Reference/filter only (options, IV, Greeks)
3. **Tardis** = Historical tick/L2/derivatives (verify account first)
4. **Exchange-native archives** = When Tardis unavailable
5. **Binance/OKX/Bybit** = Proxy-only, never live signals

**Impact:** Any code that uses Binance data as a live trigger is a violation. Must be identified in Phase 1 audit.

---

### DEC-007 — ML Authority Boundaries (Per Roadmap, Non-Negotiable)
**Date:** 2026-10-18  
**Decision:** ML begins in SHADOW MODE only. No ML model may:
- Control order placement
- Autonomously change thresholds
- Autonomously change risk limits
- Override kill-switch, freshness, risk or execution gates  
**Prerequisite chain:** deterministic replay → valid labels → temporal validation → walk-forward → THEN LightGBM shadow → THEN controlled paper proposal  
**LLM/RL/GNN with order authority:** Explicitly forbidden without separate authorization.

---

### DEC-008 — Phase 1 evidence classes are explicit
**Date:** 2026-10-20  
**Decision:** Phase 1 separates STATIC (source at file:line), RUNTIME-JOURNAL (existing PAPER CSV/SQLite), RUNTIME-LOG (`logs/engine.log*`), and ISOLATED-PROBE evidence. A claim is only as strong as its class.  
**Why:** The code path and the observed behavior differ materially (e.g., five components deweighted at runtime).  
**Impact:** `docs/PHASE1_ARCHITECTURE_MAP.md`, `PHASE1_DECISION_LOG_EVIDENCE.md` state evidence class per finding. Runtime claims are limited to local PAPER artifacts.

### DEC-009 — Phase 1 makes no strategy/risk/execution changes
**Date:** 2026-10-20  
**Decision:** Phase 1 is diagnosis only. No threshold, weight, risk limit, gate, or execution behavior is changed. All findings are captured in `docs/PHASE1_CORRECTION_BACKLOG.md`.  
**Why:** The user's instruction freezes production behavior; a no-trade system must not be "fixed" by loosening gates.  
**Impact:** `git diff --stat -- '*.py'` is empty; the 6 baseline test failures remain red as acceptance targets for Phase 3.

### DEC-010 — Delta execution price is a P0 blocker
**Date:** 2026-10-20  
**Decision:** The current official Delta WS path cannot supply the execution price used by futures entries. `ob_l1`/`ob_l2`/`trades` have no mark/last/index; parsers force them to zero; `_parse_ticker` is never called.  
**Evidence:** `adapters/delta_ws_marketdata.py:261-275`, `:455-531`; `main_async.py:1071-1074`; runtime mark/last non-zero in 2 of 626,201 reference rows.  
**Impact:** No futures candidate can be priced on the observed path (`DELTA_PRICE_MISSING`). C-01 must close before any execution work; no fallback may silently substitute another venue.

### DEC-011 — Spot/perp symbol identity is an open data gap
**Date:** 2026-10-20  
**Decision:** Treat the identical `BTCUSDT`/`ETHUSDT` spot and perp configuration as a confirmed defect (A-05), not an intentional alias. The spot CVD branch is unreachable and the adapter aliases official perp data onto both keys.  
**Why:** Cross-exchange spot analysis currently compares perp to perp.  
**Impact:** Phase 2 must either acquire a genuine spot instrument or explicitly scope out spot CVD (C-17). No silent alias is acceptable.

### DEC-012 — Options PAPER bypass is recorded; LIVE stays fail-closed
**Date:** 2026-10-20  
**Decision:** The options PAPER path bypasses the futures execution-intelligence gate set (event risk, EV, final freshness). This is a P1 control gap (C-06). Options LIVE remains intentionally disabled (`execution/instrument_router.py:44-53`).  
**Why:** No options LIVE may be enabled while a risk gate is bypassed.  
**Impact:** Options must receive an equivalent gate set (or a documented reduced set with tests) before any activation. No change was made in Phase 1.

### DEC-013 — Event risk is funding-window-only today
**Date:** 2026-10-20  
**Decision:** Event risk currently enforces only the Deribit funding window; major expiry/FOMC/CPI are unsupported and become UNKNOWN in strict mode. Do not describe the system as having general event-risk coverage.  
**Evidence:** `execution/event_risk.py:20-36`, `:106-114`.  
**Impact:** C-09 requires a versioned calendar before any strategy validation claims event-risk robustness.

### DEC-014 — Phase 2 data must clear the gate before analytics
**Date:** 2026-10-20  
**Decision:** Phase 2 starts with data acquisition/storage/validation per `docs/PHASE1_PHASE2_DATA_REQUIREMENTS.md`, not with strategy or model edits. Phase 2 entry requires Delta execution truth, synchronized chains, trade IDs/sequence, event calendar, decision ledger, and point-in-time labels.  
**Why:** Without these, any later score/ML result is uninterpretable.  
**Impact:** Phase 1 stops here. Phase 2 is NOT started in this session.

### DEC-015 — Optional tools and stores remain deferred/off
**Date:** 2026-10-20  
**Decision:** GSD, Ralph Wiggum, CodeRabbit, hosted browser/data acquisition, and optional PAPER stores remain unused/off. Ralph Wiggum, if ever used, is bounded-loop only. CodeRabbit requires explicit authorization due to hosted upload.  
**Why:** No Phase 1 need; user rules prohibit unauthorized accounts/uploads and unbounded loops.  
**Impact:** No hosted data, paid acquisition, or credential use occurred.

### DEC-016 — Runtime evidence is PAPER-only and time-bounded
**Date:** 2026-10-20  
**Decision:** Runtime conclusions are scoped to local journals (2026-09-13…27) and logs (2026-09-22…27). No VPS/production logs were supplied; no claim is made outside those artifacts.  
**Why:** Prevent over-generalizing PAPER evidence to live behavior.  
**Impact:** `PHASE1_DECISION_LOG_EVIDENCE.md` §7 lists proven vs unproven items, including the absence of any runtime BUY_CALL/BUY_PUT example.

---

### DEC-017 — Official 3-Pillar Institutional Architecture Amendment
**Date:** 2026-11-08  
**Authority:** User-approved roadmap amendment. The source DOCX and its SHA-256 remain unchanged; this decision is the controlling interpretation where the original proxy-only wording conflicts.

| Pillar | Venue role | Required flags | Non-negotiable boundary |
|---|---|---|---|
| 1 | **Deribit — Primary Options Reference / Filter Venue** | `live_reference_allowed=True`, `reference_only=True`, `execution_allowed=False` | Options, IV, Greeks and options-flow context may filter a candidate but may never place an order. |
| 2 | **Binance Futures — Authoritative Global Perp Reference / Filter Venue; Bybit explicit fallback** | `live_reference_allowed=True`, `reference_only=True`, `execution_allowed=False` | Active live reference for OI velocity, 8-hour funding settlement, the 4-quadrant institutional-flow matrix (`ΔPrice × ΔOI × CVD × Funding`) and cross-exchange lead-lag. It is not merely an offline backtest proxy. |
| 3 | **Delta Exchange India — Primary Execution & Local Trigger Venue** | `execution_allowed=True` | Every order requires fresh Delta local L2 order-book, spread and local trigger confirmation in addition to the reference filters and all risk/execution gates. |

**Safety invariant:** Reference signals alone can never trigger an order. Missing/stale Binance data may use Bybit only as an explicitly provenance-tagged fallback; missing/stale Delta L2, spread or trigger confirmation fails closed. Historical proxy artifacts retain their original `proxy_only` provenance and are not retroactively promoted.

**Impact:** Supersedes the Binance/Bybit “never live signals” clause in DEC-006 and the corresponding original-roadmap interpretation in ARCH-03. “Live reference allowed” never means execution authority. Phase 3–5 venue-state separation and reference-only execution refusal remain mandatory.
**Reconfirmation (2026-11-08):** verified propagated — `docs/MASTER_INSTRUCTIONS.md` (Non-Negotiable Rule 1 + venue authority flags), `docs/ROADMAP_REQUIREMENTS.md` (ARCH-02…ARCH-05 amended), `docs/TOOL_REGISTRY.md` (blocked-deps paragraph now cites DEC-017; historical Phase 1/2 `PROXY-ONLY` rows retain original artifact provenance), `docs/NEXT_SESSION.md` (2026-11-08 section). No production code, gate or threshold changed.
