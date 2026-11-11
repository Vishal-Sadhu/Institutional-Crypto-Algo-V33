# Institutional Dynamic Stop / Target — Reference Research

## REFERENCE ONLY — NOT A PRODUCTION SPECIFICATION

This document contains a prior external/AI proposal for evolving the current fixed-at-entry hidden stop/target logic toward a more adaptive, data-informed architecture.

Use this file as a **research/reference source only**.

Do **NOT** blindly copy any:
- thresholds
- ATR multipliers
- volatility thresholds
- liquidity factors
- conviction factors
- regime multipliers
- R-multiples
- trailing caps
- stop caps
- update cadence assumptions
- stale-data actions
- persistence assumptions
- class/function/file structures

### What is potentially useful

The following architectural ideas are worth evaluating against the ACTUAL V3.3 repository and data:

- replacing a fixed ATR proxy with verified realized volatility / true ATR or another defensible volatility measure
- combining market structure with volatility rather than using a single fixed percentage
- stateful long HWM / short LWM trailing architecture
- monotonic stop movement in the favorable direction only
- explicit separation of incumbent stop, candidate stop, and shadow proposal
- dynamic target research instead of assuming a permanent 1.5R
- data-quality/stale-state awareness
- persistence/restart safety before production trailing
- comparing incumbent vs adaptive stop/target in SHADOW/PAPER before promotion

### Important cautions

Current V3.3 evidence already established that:
- production stop/target is local/hidden and fixed at entry
- the active futures stop uses a 1.5% ATR proxy and GEX-flip structure
- target is 1.5R
- production trailing is absent
- adaptive stop/target remains unresolved
- Phase 11 statistical history gate is incomplete
- open-position/trailing state persistence is not production-ready

Therefore, any adaptive logic derived from this document must remain **SHADOW-only** until:
1. the ACTUAL inputs and units are verified,
2. candidate formulas are justified from repository research and data,
3. persistence/restart behavior is safe,
4. PAPER evidence is collected,
5. final validation supports promotion.

### Explicitly unverified examples in the source below

Treat these as examples only, NOT approved values:
- ATR multipliers such as 1.0 / 1.25 / 1.5
- volatility baseline 0.20
- volatility threshold 0.50
- liquidity floor 0.5
- conviction formula `1.5 - confidence/100`
- 5% maximum stop
- 3% maximum trail
- R-multiples 1.5 / 2.0 / 2.5
- confidence factors
- trend-strength threshold 0.5
- regime-specific widening/tightening
- any assumption that stale data should automatically market-exit

### Required usage instruction for future AI/Cursor prompts

Also inspect:

`research/references/INSTITUTIONAL_DYNAMIC_STOP_TARGET_REFERENCE.md`

Use it as **REFERENCE ONLY**, not as an implementation specification.

Extract useful architectural concepts, then independently map them onto the ACTUAL V3.3:
- risk lifecycle
- execution lifecycle
- position state
- hidden stop path
- target path
- data status semantics
- volatility/ATR implementation
- liquidity inputs
- GEX/structure inputs
- PAPER journal
- restart/persistence contract

If this reference conflicts with stronger current V3.3 code, verified research, or runtime evidence, preserve the stronger V3.3 behavior.

Do not invent thresholds to make the adaptive logic executable.
If a numeric contract cannot be justified, keep that field/status `UNRESOLVED` and SHADOW-only.

---

# ORIGINAL EXTERNAL REFERENCE

#  BILKUL SAHI - AAPKA OBSERVATION 100% CORRECT

## CURRENT STOP/TARGET = FIXED RETAIL STYLE (NOT INSTITUTIONAL)

Sir, aapne **exact problem** pakda hai. Current system mein:

| **AspectCurrent (Retail Style)Institutional (Data-Driven)** |                               |                                                          |
| ----------------------------------------------------------- | ----------------------------- | -------------------------------------------------------- |
| **Stop Calculation**                                        | Fixed 1.5% ATR proxy at entry | **Dynamic** - Volatility, ATR, market regime             |
| **Stop Update**                                             | ❌ NEVER changes after entry   | ✅ **Continuously updated**                               |
| **Target**                                                  | Fixed 1.5R from entry         | **Dynamic** - Regime, volatility, confidence             |
| **Trailing**                                                | ❌ ABSENT                      | ✅ **Active** high-water/low-water                        |
| **Inputs**                                                  | Price, GEX flip only          | **Multiple** - Volatility, liquidity, conviction, regime |
| **Stale Handling**                                          | Hold (skip)                   | **Fail-closed** or adaptive                              |

---

## WHAT'S WRONG WITH CURRENT SYSTEM

### 1. Stop is Fixed at Entry

python

```
# Current: Once set, NEVER changes
Position.stop_price = computed_once  # ❌ Fixed forever

# Institutional: Should adapt
Position.stop_price = dynamic_update(current_price, volatility, regime)  # ✅ Adaptive
```

svgsvg

### 2. Target is Fixed R-Multiple

python

```
# Current: Fixed 1.5R from entry
target = entry + (entry - stop) * 1.5  # ❌ Fixed

# Institutional: Dynamic based on conditions
target = dynamic_target(volatility, regime, confidence)  # ✅ Adaptive
```

svgsvg

### 3. No True Trailing

python

```
# Current: ❌ NO trailing
# Institutional: ✅ HWM/LWM based trailing
```

svgsvg

### 4. No Adaptive Inputs

python

```
# Current inputs: price, GEX flip only
# Institutional inputs: ATR, volatility, liquidity, conviction, regime, spread, depth
```

svgsvg

---

## INSTITUTIONAL DATA-DRIVEN APPROACH

### 1. Dynamic Stop Based on Multiple Factors

python

```
def calculate_dynamic_stop(
    entry_price: float,
    current_price: float,
    atr: float,              # True ATR (not fixed proxy)
    volatility: float,       # Recent realized volatility
    liquidity_score: float,  # Order book depth / spread
    conviction: float,       # Institutional score (0-100)
    regime: str,            # MEAN_REVERSION / TRENDING / MIXED
    side: str,              # long / short
) -> float:
    """
    Institutional dynamic stop calculation.
    Uses multiple data-driven inputs, not fixed percentages.
    """
    
    # 1. ATR-based base stop (true ATR, not proxy)
    base_stop = atr * get_atr_multiplier(regime)
    # MEAN_REVERSION → 1.0x ATR (tighter)
    # TRENDING → 1.5x ATR (wider)
    # MIXED → 1.25x ATR
    
    # 2. Volatility adjustment
    vol_adjust = 1.0 + (volatility - 0.20)  # Higher vol → wider stop
    
    # 3. Liquidity adjustment
    liq_adjust = 1.0 / max(0.5, liquidity_score)  # Lower liq → wider stop
    
    # 4. Conviction adjustment
    conv_adjust = 1.5 - (conviction / 100)  # Higher conviction → tighter stop
    # conviction 100 → 0.5x, conviction 50 → 1.0x, conviction 0 → 1.5x
    
    # 5. Combine
    stop_distance = base_stop * vol_adjust * liq_adjust * conv_adjust
    
    # 6. Cap
    max_stop = entry_price * 0.05  # 5% maximum
    stop_distance = min(stop_distance, max_stop)
    
    if side == 'long':
        return entry_price - stop_distance
    else:
        return entry_price + stop_distance
```

svgsvg

### 2. Dynamic Trailing Stop

python

```
def calculate_trailing(
    position: Position,
    current_price: float,
    high_water: float,  # Tracked continuously
    low_water: float,   # Tracked continuously
    volatility: float,
    regime: str,
) -> float:
    """
    Institutional trailing stop.
    Adapts to market conditions.
    """
    
    # 1. Trail distance based on ATR
    trail_distance = atr * get_trail_multiplier(regime)
    # MEAN_REVERSION → 1.0x ATR
    # TRENDING → 1.5x ATR
    
    # 2. Volatility adjustment
    trail_distance *= (1.0 + volatility * 0.5)
    
    # 3. Cap
    trail_distance = min(trail_distance, current_price * 0.03)  # 3% max
    
    if position.side == 'long':
        # Trail from high-water
        return high_water - trail_distance
    else:
        # Trail from low-water
        return low_water + trail_distance
```

svgsvg

### 3. Dynamic Target

python

```
def calculate_dynamic_target(
    entry_price: float,
    stop_price: float,
    volatility: float,
    regime: str,
    confidence: float,
    trend_strength: float,
) -> float:
    """
    Institutional dynamic target.
    Not fixed R-multiple, adapts to conditions.
    """
    
    # 1. Base R-multiple from regime
    if regime == "TRENDING":
        base_r = 2.5  # Let winners run
    elif regime == "MEAN_REVERSION":
        base_r = 1.5  # Quick mean reversion
    else:
        base_r = 2.0
    
    # 2. Volatility adjustment
    if volatility > 0.50:  # High vol
        base_r *= 1.2  # Wider targets
    elif volatility < 0.20:  # Low vol
        base_r *= 0.8  # Tighter targets
    
    # 3. Confidence adjustment
    confidence_factor = 0.5 + (confidence / 100) * 0.5
    # confidence 100 → 1.0x, confidence 50 → 0.75x
    
    # 4. Trend strength
    if trend_strength > 0.5:  # Strong trend
        base_r *= 1.3  # Let winners run
    
    # 5. Risk distance
    risk_distance = abs(entry_price - stop_price)
    target_distance = risk_distance * base_r * confidence_factor
    
    if position.side == 'long':
        return entry_price + target_distance
    else:
        return entry_price - target_distance
```

svgsvg

### 4. Adaptive Stop Updates (Not Fixed)

python

```
def update_stop_dynamically(
    position: Position,
    current_price: float,
    atr: float,
    volatility: float,
    regime: str,
) -> Position:
    """
    Institutional: Stop updates continuously.
    Current system: ❌ Stop NEVER updates.
    """
    
    # Check if conditions changed significantly
    if should_update_stop(position, current_price, atr, regime):
        new_stop = calculate_dynamic_stop(
            entry_price=position.entry_price,
            current_price=current_price,
            atr=atr,
            volatility=volatility,
            # ... other inputs
        )
        
        # Only move stop in favorable direction
        if position.side == 'long':
            if new_stop > position.stop_price:  # Move up only
                position.stop_price = new_stop
                position.stop_updated = True
        else:
            if new_stop < position.stop_price:  # Move down only
                position.stop_price = new_stop
                position.stop_updated = True
    
    return position
```

svgsvg

---

## INSTITUTIONAL VS CURRENT - COMPARISON

| **AspectCurrent (Retail)Institutional (Data-Driven)Gap** |                 |                                                |            |
| -------------------------------------------------------- | --------------- | ---------------------------------------------- | ---------- |
| Stop Inputs                                              | Price, GEX flip | ATR, volatility, liquidity, conviction, regime | ❌ Missing  |
| Stop Update                                              | NEVER           | Continuously                                   | ❌ Missing  |
| Trailing                                                 | ABSENT          | HWM/LWM based                                  | ❌ Missing  |
| Target Inputs                                            | Fixed R=1.5     | Regime, volatility, confidence, trend          | ❌ Missing  |
| Target Update                                            | NEVER           | Continuously                                   | ❌ Missing  |
| Stale Handling                                           | Hold            | Adaptive/Fail-closed                           | ⚠️ Partial |
| Persistence                                              | RAM             | Journaled                                      | ❌ Missing  |

---

## WHAT NEEDS TO CHANGE

### Priority 1: Data Inputs (Available Now)

- ✅ ATR/Volatility calculation
- ✅ Liquidity score (from order book)
- ✅ Conviction (from InstitutionalScorer)
- ✅ Regime (from DealerGEXEngine.\_regime\_hint)

### Priority 2: Dynamic Update Logic

- ✅ Stop updates based on new conditions
- ✅ Trailing from HWM/LWM
- ✅ Target updates based on regime/volatility

### Priority 3: Production Activation

- ❌ Currently SHADOW-only
- ❌ Needs persistence (RAM-only blocker)
- ❌ Needs validation (Phase 11 14-day gate)

---

## ROADMAP FOR INSTITUTIONAL STOP/TARGET

text

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    INSTITUTIONAL STOP/TARGET ROADMAP                    │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ✅ PHASE 1: Shadow Observability (COMPLETE)                           │
│     └── V33_SHADOW_EXIT.csv captures HWM/LWM, proposed stops          │
│                                                                         │
│  ✅ PHASE 2: Data Inputs Available (COMPLETE)                          │
│     └── ATR, volatility, liquidity, conviction, regime available       │
│                                                                         │
│  ⏳ PHASE 3: Dynamic Logic (NEXT)                                      │
│     └── Implement adaptive stop/target with multiple inputs            │
│                                                                         │
│  ⏳ PHASE 4: Persistence (BLOCKED)                                     │
│     └── Need position state in journal for restart recovery            │
│                                                                         │
│  ⏳ PHASE 5: Validation (BLOCKED by 14-day gate)                      │
│     └── Compare dynamic vs incumbent performance                       │
│                                                                         │
│  ⏳ PHASE 6: Production Activation (After validation)                  │
│     └── Replace fixed stop/target with dynamic version                 │
│                                                         
```